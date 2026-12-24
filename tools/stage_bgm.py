"""腰带工坊的阶段音乐工程。只把 v3.9.2 已认识的 WAV 和 op.json 交给腰带。"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import tempfile
import wave
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import miniaudio
import numpy as np

import op_configurator as op


@dataclass(frozen=True)
class Stage:
    key: str
    name: str
    event: str
    seconds: float
    trigger: str = ""

    @property
    def loop(self):
        return not self.trigger


STAGES = (
    Stage("home", "空闲待机", "开机及解除后，低音量循环", 19.2),
    Stage("standby", "刷卡识别", "首次刷卡，选定角色", 1.2, "standby.scan"),
    Stage("idle", "等待确认", "刷卡后，等待点屏", 6.4),
    Stage("confirm", "认证通过", "点屏确认", .8, "standby.tap"),
    Stage("ready", "等待变身", "确认后，等待再次刷卡", 6.4),
    Stage("transform", "变身启动", "再次刷卡，启动变身", 7.2, "confirmed.scan"),
    Stage("awake", "变身待机", "变身后循环，必杀结束后返回", 9.6),
    Stage("voice", "变身后刷卡", "变身后再次刷卡", 1.6, "transformed.scan"),
    Stage("finisher", "必杀技", "短按屏幕，松手触发", 3.2, "transformed.tap"),
    Stage("release", "解除变身", "按住屏幕满 2 秒，松手触发", 5., "transformed.longpress"),
)
BY_KEY = {s.key: s for s in STAGES}
LOOPS = tuple(s.key for s in STAGES if s.loop)
STEMS = {"standby": "01", "confirm1": "03", "transform": "05",
         "voice1": "07", "finisher1": "08", "release": "09"}
EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg"}
META = Path("_src/bgm/project.json")
SR = 22050


@dataclass(frozen=True)
class Edit:
    # source 是音乐内容摘要，空字符串表示使用原配乐。
    source: str = ""
    label: str = ""
    gain: int = 100
    start: float = 0.
    length: float = 0.
    enabled: bool = True

    def check(self):
        if (not isinstance(self.source, str) or not isinstance(self.label, str)
                or self.source and not re.fullmatch(r"[a-f0-9]{64}\.(wav|mp3|flac|ogg)", self.source)
                or type(self.enabled) is not bool):
            raise ValueError("音乐工程中的素材记录无效")
        if type(self.gain) is not int or not 0 <= self.gain <= 150:
            raise ValueError("音乐音量需在 0 到 150% 之间")
        for value in (self.start, self.length):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("音乐起点和长度请填写非负秒数")
        if self.length and not .25 <= self.length <= 30:
            raise ValueError("循环时长可设为 0.25 至 30 秒，填 0 自动匹配")
        return self


@dataclass
class Audio:
    rate: int
    mix: np.ndarray
    music: np.ndarray | None
    separate: bool

    @property
    def seconds(self):
        return len(self.mix) / self.rate

    def wav(self, solo=False):
        if solo and self.music is None:
            raise ValueError("没有独立音乐轨，请先选择一首配乐")
        return encode(self.music if solo else self.mix, self.rate)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(samples, rate):
    data = io.BytesIO()
    with wave.open(data, "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", ""))
        f.writeframes(np.rint(np.clip(samples, -32768, 32767)).astype("<i2").tobytes())
    return data.getvalue()


def decode(data, rate=None):
    """单声道，浮点内部处理，幅值按 int16 计。避免重采样已经合规的原声。"""
    if not data:
        raise ValueError("音频文件为空")
    try:
        with wave.open(io.BytesIO(data)) as f:
            if f.getnchannels() == 1 and f.getsampwidth() == 2 and rate in (None, f.getframerate()):
                a = np.frombuffer(f.readframes(f.getnframes()), "<i2")
                if len(a) != f.getnframes() or not len(a):
                    raise ValueError("WAV 文件为空或不完整")
                return f.getframerate(), a.astype(np.float32)
            rate = rate or f.getframerate()
    except (wave.Error, EOFError):
        pass
    rate = rate or SR
    try:
        snd = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16,
                               nchannels=1, sample_rate=rate)
        x = np.frombuffer(snd.samples, "<i2").astype(np.float32)
    except Exception as exc:
        raise ValueError("无法解码音频，请使用 WAV、MP3、FLAC 或 OGG") from exc
    if not len(x):
        raise ValueError("没有可用的音频采样")
    return rate, x


def _seam(x, rate):
    """将接缝两侧柔和拉到同一点，循环采样数不变。"""
    k = min(len(x)//4, round(.006 * rate))
    if k:
        edge = (x[0]+x[-1]) * .5
        slope = np.linspace(1, 0, k, dtype="f4") ** 2
        x[:k] += (edge - x[0]) * slope
        x[-k:] += (edge - x[-1]) * slope[::-1]
    return x


def _slice(x, n, rate, start, loop):
    pos = round(start * rate)
    if pos >= len(x):
        raise ValueError(f"起点超出音乐长度（全长 {len(x)/rate:.2f} 秒）")
    part = x[pos:pos+n].copy()
    if len(part) < n:
        part = np.resize(_seam(part, rate), n)
    if loop:
        return _seam(part, rate)
    # 动作保留原声的头尾，淡入淡出只作用于新配乐。
    for sec, clip in ((.028, part), (.105, part[::-1])):
        k = min(len(clip)//3, round(sec*rate))
        if k:
            clip[:k] *= np.linspace(0, 1, k, dtype="f4")
    return part


def _stem_music(folder, name, rate, original):
    """仅在分轨可逐样本还原成品时使用，防止给同名的新文件减去旧音乐。"""
    if name not in STEMS:
        return None
    base = folder.parent.parent
    for root in (folder / "_src/分轨", base / "后期分轨",
                 base / "release/腰带系统_失控共鸣_叙拉古徽标版/后期分轨"):
        if not root.is_dir():
            continue
        total, music, valid = np.zeros_like(original), None, True
        for p in sorted(root.glob(STEMS[name] + "_*.wav")):
            try:
                hz, x = decode(p.read_bytes())
            except (OSError, ValueError):
                valid = False
                break
            if hz != rate or x.shape != original.shape:
                valid = False
                break
            total += x
            if p.stem.endswith("_音乐"):
                music = x
        if valid and music is not None and np.max(np.abs(original - total)) <= 3:
            return music
    return None


def _safe(folder, relative):
    p = folder / relative
    if p == folder or not p.resolve().is_relative_to(folder) or ".." in Path(relative).parts:
        raise ValueError("素材路径超出当前角色目录")
    return p


def _local_name(name):
    if (not name or re.search(r'[\\/:\s*?"<>|\x00-\x1f]', name) or name.endswith(".")
            or len(name.encode("utf8")) > 19 or (hasattr(os.path, "isreserved") and os.path.isreserved(name))):
        raise ValueError(f"请把音效「{name}」换成当前角色目录中的本地文件名后再编辑配乐")
    return name


def targets(stage, model, folder):
    if stage.loop:
        return [stage.key]
    action = model["actions"].get(stage.trigger, {})
    sound = action.get("sound", op.FIRMWARE_DEFAULTS[stage.trigger][0])
    if not sound:
        return []
    if "sound" in action and sound in model["pools"]:
        names = model["pools"][sound]
    elif sound in ("confirm", "voice", "finisher"):
        names = []
        for i in range(1, 100):
            if not (folder / f"{sound}{i}.wav").is_file():
                break
            names.append(f"{sound}{i}")
        if not names:
            names = [sound + "1"]
    else:
        names = [sound]
    return list(dict.fromkeys(_local_name(n) for n in names))


def _json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf8")


def config_bytes(model):
    return _json_bytes(json.loads(op.json_tidy(op.build_json(model))))


def commit(folder, files):
    """所有文件先暂存。替换失败时按逆序回滚，含原先不存在的文件。"""
    folder = Path(folder).resolve()
    if not files:
        return
    tmp = Path(tempfile.mkdtemp(prefix=".studio-", dir=folder))
    applied, keep = [], False
    try:
        batch = []
        for i, (name, content) in enumerate(files.items()):
            dest = _safe(folder, name)
            staged = tmp / f"{i}.new"
            if content is not None:
                if isinstance(content, Path):
                    shutil.copyfile(content, staged)
                else:
                    staged.write_bytes(content)
            backup = None
            if dest.exists():
                backup = tmp / f"{i}.bak"
                shutil.copyfile(dest, backup)
            batch.append((dest, staged, backup))
        for dest, staged, backup in batch:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if staged.exists():
                os.replace(staged, dest)
            else:
                dest.unlink(missing_ok=True)
            applied.append((dest, backup))
    except BaseException as exc:
        for dest, backup in reversed(applied):
            try:
                if backup is None:
                    dest.unlink(missing_ok=True)
                else:
                    os.replace(backup, dest)
            except OSError:
                keep = True
        if keep:
            raise OSError(f"写入失败，部分文件无法回滚。备份保留在 {tmp}") from exc
        raise
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def _stored(path):
    return path.read_bytes() if path.is_file() else None


def _base_file(sha, music=False):
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("原声备份索引无效")
    return META.parent / "base" / (sha + (".music.wav" if music else ".wav"))


def _loop_routes(folder, model, keys):
    """常规角色的 idle:* 会抢占 ready / awake 选曲。复用原画面，让固件按状态选曲。"""
    files = {}
    if not model["extra"].get("loopBgm"):
        return files
    idle = _safe(folder, "anim/idle")
    if not (idle / "f001.jpg").is_file():
        return files
    for trigger, defaults in op.FIRMWARE_DEFAULTS.items():
        action = model["actions"].get(trigger, {})
        next_state = action.get("next", defaults[4] or trigger.split(".")[0])
        loop = {"confirmed": "ready", "transformed": "awake"}.get(next_state)
        if not loop or loop not in keys:
            continue
        parts = action.get("anim", defaults[1])
        if not parts or not any(p in ("idle:*", "idle:x") for p in parts):
            continue
        for p in idle.iterdir():
            if p.is_file() and re.fullmatch(r"(f\d+\.jpg|box\.txt)", p.name, re.I):
                target = Path("anim/bgmwait") / p.name
                dest = _safe(folder, target)
                if dest.is_file() and dest.read_bytes() != p.read_bytes():
                    raise ValueError("anim/bgmwait 已有不同画面，请先在行为页选择相应的等待动画")
                if not dest.is_file():
                    files[target] = _safe(folder, p)
        model["actions"].setdefault(trigger, {})["anim"] = [
            "bgmwait:*" if p in ("idle:*", "idle:x") else p for p in parts]
    return files


class Session:
    """单角色工程。试听和输出共用 render，保存后再改始终从原始音轨混合。"""
    def __init__(self, folder, model=None):
        self.folder = Path(folder).resolve()
        self.op_path = _safe(self.folder, "op.json")
        self.meta_path = _safe(self.folder, META)
        self.op_before = _stored(self.op_path)
        self.meta_before = _stored(self.meta_path)
        if model is None:
            model, err = op.load_opjson(self.op_path)
            if err:
                raise ValueError("op.json 无法读取，" + err)
        self.model = model
        self.original_model = config_bytes(model)
        self.edits = {s.key: Edit() for s in STAGES}
        self.refs = {}
        if self.meta_before is not None:
            try:
                doc = json.loads(self.meta_before)
                if doc["version"] != 1 or not isinstance(doc["files"], dict):
                    raise ValueError("不支持的版本")
                for key, d in doc["stages"].items():
                    if key not in BY_KEY:
                        raise ValueError(f"未知阶段 {key}")
                    self.edits[key] = Edit(**d).check()
                self.refs = doc["files"]
                for name, ref in self.refs.items():
                    _local_name(name)
                    if ref["base"]:
                        _base_file(ref["base"])
                    if ref["key"] not in BY_KEY or not re.fullmatch("[0-9a-f]{64}", ref["output"]):
                        raise ValueError("未知文件")
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"无法读取 {META}，请检查工程文件。{exc}") from exc
        self.saved = self.edits.copy()
        self.imports = {}
        self._cache = {}
        self._decoded = None
        self.refresh_files()

    def refresh_files(self):
        self._cache.clear()
        self.sizes = {p.stem.lower(): (p.stat().st_size, p.stat().st_mtime_ns)
                      for p in self.folder.glob("*.wav") if p.is_file()}
        # 池内重排后，按内容重新关联原声备份。
        self.by_output = {r["output"]: r for r in self.refs.values()}

    def names(self, key):
        return targets(BY_KEY[key], self.model, self.folder)

    def assign(self, key, path):
        if not self.names(key):
            raise ValueError("本段行为已设为静音，请先在行为配置中为它指定音效")
        path = Path(path).resolve()
        if path.suffix.lower() not in EXTENSIONS:
            raise ValueError("请选择 WAV、MP3、FLAC 或 OGG 格式的音乐")
        raw = path.read_bytes()
        sha = digest(raw) + path.suffix.lower()
        rate, data = decode(raw, SR)
        if not np.max(np.abs(data)):
            raise ValueError("选中的音乐全程静音")
        self.imports[sha] = path
        self._decoded = (sha, rate, data)
        current = self.edits[key]
        self.edits[key] = Edit(sha, path.name, current.gain if current.source else
                               (80 if BY_KEY[key].loop else 35), length=current.length)
        if BY_KEY[key].loop:
            extra = self.model["extra"]
            extra["loopBgm"] = True
            if key == "home":
                extra["homeBgm"] = True
        return len(data) / rate

    def _source(self, edit):
        source = edit.check().source
        path = self.imports.get(source) or _safe(self.folder, META.parent/"sources"/source)
        if not path.is_file():
            raise ValueError(f"找不到音乐「{edit.label}」，请重新选择音乐或恢复原配乐")
        raw = path.read_bytes()
        if digest(raw) != source.split(".")[0]:
            raise ValueError(f"音乐「{edit.label}」已更改，请重新选择")
        return raw

    def _samples(self, edit, rate):
        if not self._decoded or self._decoded[:2] != (edit.source, rate):
            self._decoded = (edit.source, rate, decode(self._source(edit), rate)[1])
        return self._decoded[2]

    def _base(self, name, stage):
        key = name, stage.key
        if key in self._cache:
            return self._cache[key]
        path = _safe(self.folder, name + ".wav")
        current = _stored(path)
        current_hash = digest(current) if current is not None else None
        ref = self.refs.get(name)
        if not ref or ref["output"] != current_hash:
            ref = self.by_output.get(current_hash)
        original = current
        music = None
        if ref:
            sha = ref["base"]
            original = _stored(_safe(self.folder, _base_file(sha))) if sha else None
            if sha and (not original or digest(original) != sha):
                raise ValueError(f"{name}.wav 的原声备份缺失或损坏，请在素材页重新导入原声")
            if sha and not stage.loop:
                stored = _stored(_safe(self.folder, _base_file(sha, True)))
                if stored:
                    music = decode(stored)[1]
        if original is not None:
            rate, x = decode(original)
            if stage.loop:
                music = x
            elif music is None:
                music = _stem_music(self.folder, name, rate, x)
            if music is not None and music.shape != x.shape:
                raise ValueError(f"{name}.wav 的分轨长度不匹配")
        else:
            rate = SR
            x = np.zeros(round(rate * stage.seconds), dtype="f4")
        result = original, rate, x, music, ref
        self._cache[key] = result
        return result

    def describe(self, key, index=0):
        names = self.names(key)
        if not names:
            return None, 0., False
        name = names[index]
        original, rate, x, music, _ = self._base(name, BY_KEY[key])
        return name, len(x)/rate if original is not None else 0., music is not None

    def render(self, key, index=0):
        stage, edit = BY_KEY[key], self.edits[key].check()
        names = self.names(key)
        if not names:
            raise ValueError(f"「{stage.name}」的行为设为静音，请先在行为页指定一个音效")
        original, rate, x, music, _ = self._base(names[index], stage)
        if edit == Edit():
            return Audio(rate, x, music, music is not None)
        if stage.loop:
            # 替换的循环用 22.05 kHz 节省 PSRAM，原配乐只调音量时不重采样。
            secs = edit.length or len(x)/rate
            if edit.source:
                rate = SR
            if not edit.enabled or not edit.gain:
                silent = np.zeros(round(rate*min(.5, secs)), dtype="f4")
                return Audio(rate, silent, silent, True)
            dry = np.zeros(round(secs*rate), dtype="f4")
        else:
            dry = x if music is None else x - music
        n = len(dry)
        if not edit.enabled or not edit.gain:
            track = np.zeros(n, dtype="f4")
        elif edit.source:
            samples = self._samples(edit, rate)
            track = _slice(samples, n, rate, edit.start, stage.loop)
            peak = max(float(np.max(np.abs(track))), 1.)
            # 兼顾响度与瞬态余量。过于安静的引子不做无限放大。
            rms = max(float(np.mean(track**2))**.5, 1.)
            track *= min(24500/peak, (4400 if stage.loop else 7900)/rms, 8.)
        elif music is not None:
            if edit.start or n != len(music):
                track = _slice(music, n, rate, edit.start, stage.loop)
            else:
                track = music.copy()
        elif original is None:
            raise ValueError(f"「{stage.name}」还没有素材，请先选择音乐")
        else:
            raise ValueError("没有独立配乐可调，请先选择一首音乐")
        track *= edit.gain/100.
        # 仅在接近满幅的瞬态柔和压低新增配乐。单个满幅原声采样不应压低整段音乐。
        if np.max(np.abs(dry+track)) > 32767:
            room = np.maximum(0., np.where(track >= 0, 32767-dry, 32768+dry))
            hot = np.abs(track) > .85 * room
            t, cap = track[hot], room[hot]
            excess = (np.abs(t) - .85 * cap) / np.maximum(.15 * cap, .01)
            track[hot] = np.sign(t) * cap * (.85 + .15 * np.tanh(excess))
        return Audio(rate, dry + track, track, music is not None or stage.loop)

    def changed(self, key):
        if self.edits[key] != self.saved[key]:
            return True
        if self.edits[key] == Edit():
            return False
        try:
            names = self.names(key)
            if not names:
                return False
            for name in names:
                ref = self.refs.get(name)
                if not ref or ref["key"] != key or self._base(name, BY_KEY[key])[4] != ref:
                    return True
        except (ValueError, OSError):
            return True
        return False

    def dirty(self):
        return (self.original_model != config_bytes(self.model)
                or any(self.changed(s.key) for s in STAGES))

    def _save_audio(self, key, files, refs):
        stage, edit = BY_KEY[key], self.edits[key].check()
        names = self.names(key)
        if not names and edit != Edit():
            raise ValueError(f"「{stage.name}」已设为静音，请指定音效或恢复原配乐")
        if edit.source:
            src = META.parent / "sources" / edit.source
            dest = _safe(self.folder, src)
            if not dest.exists() or digest(dest.read_bytes()) != edit.source.split(".")[0]:
                files[src] = self._source(edit)
        for i, name in enumerate(names):
            path = _safe(self.folder, name + ".wav")
            stat = path.stat() if path.is_file() else None
            if self.sizes.get(name.lower()) != ((stat.st_size, stat.st_mtime_ns) if stat else None):
                raise ValueError(f"{name}.wav 已被其他程序更改，请重新载入角色")
            original, rate, x, music, ref = self._base(name, stage)
            if edit == Edit():
                if ref:
                    files[path.name] = original
                refs.pop(name, None)
                continue
            sha = digest(original) if original is not None else ""
            if sha:
                base = _base_file(sha)
                if not _safe(self.folder, base).exists():
                    files[base] = original
                if music is not None and not stage.loop:
                    split = _base_file(sha, True)
                    if not _safe(self.folder, split).exists():
                        files[split] = encode(music, rate)
            wav = self.render(key, i).wav()
            files[path.name] = wav
            refs[name] = {"key": key, "base": sha, "output": digest(wav)}

    def plan(self):
        """返回待提交文件和最终配置，不改工程或磁盘。"""
        import copy
        if _stored(self.op_path) != self.op_before or _stored(self.meta_path) != self.meta_before:
            raise ValueError("配置已被其他程序更改，请重新载入角色")
        model = copy.deepcopy(self.model)
        keys = [s.key for s in STAGES if self.changed(s.key)]
        refs = self.refs.copy()
        files = {}
        for key in keys:
            if self.edits[key] != Edit():
                used = {n.lower() for n in self.names(key)}
                for other in STAGES:
                    if other.key == key:
                        continue
                    try:
                        shared = used.intersection(n.lower() for n in self.names(other.key))
                    except ValueError:
                        continue
                    if shared:
                        raise ValueError(f"「{BY_KEY[key].name}」和「{other.name}」共用 "
                                         f"{sorted(shared)[0]}.wav，请先在行为页分开指定音效")
            try:
                self._save_audio(key, files, refs)
            except ValueError as exc:
                raise ValueError(f"「{BY_KEY[key].name}」{exc}") from exc
        if keys:
            files[META] = _json_bytes({"version": 1, "files": refs,
                                      "stages": {k: asdict(e) for k, e in self.edits.items() if e != Edit()}})
        if keys or self.original_model != config_bytes(model):
            routed = {k for k in ("ready", "awake") if self.edits[k] != Edit()}
            files.update(_loop_routes(self.folder, model, routed))
        errors = op.firmware_errors(model)
        if errors:
            raise ValueError("\n".join(errors))
        if self.original_model != config_bytes(model) or self.op_before is None:
            files["op.json"] = config_bytes(model)
        return files, model

    def save(self):
        files, model = self.plan()
        commit(self.folder, files)
        self.__init__(self.folder, model)
        return list(files)


def preview(session):
    """按 belt_music.h 的压低、淡入和换曲时序做快速试听，随机池取首条。"""
    sr = SR
    silence = np.zeros(sr, dtype="f4")
    extra = session.model["extra"]
    active = extra.get("loopBgm", False)
    home = active and extra.get("homeBgm", extra.get("camera", False))

    def audio(key):
        if not session.names(key):
            return np.zeros(0, dtype="f4")
        item = session.render(key)
        if item.rate == sr:
            return item.mix
        return decode(item.wav(), sr)[1]

    def available(key):
        return session.edits[key] != Edit() or session.describe(key)[1] > 0

    def ramp(t, at, seconds, start, end):
        p = np.clip((t-at)/seconds, 0, 1)
        return start + (end-start)*p*p*(3-2*p)

    banks = {"home": audio("home" if available("home") else "idle") if home else silence}
    for key in ("idle", "ready", "awake"):
        banks[key] = (audio(key) if available(key) else banks["home"]) if active else silence
    track, pos, volume = "home", 2*sr, 136
    pre = np.arange(pos)
    sections = [banks[track][pre % len(banks[track])] * (ramp(pre/sr, 0, .3, 0, volume)/255)**2]
    cues = [("home", 0.)]
    cursor = pos
    for key, after, hold in (("standby", "idle", 2.), ("confirm", "ready", 2.),
                             ("transform", "awake", 2.5), ("voice", "awake", 1.),
                             ("finisher", "awake", 2.), ("release", "home", 2.)):
        a = audio(key) if available(key) else np.zeros(0, dtype="f4")
        n = len(a) + round(hold * sr)
        indices = np.arange(n)
        t = indices / sr
        handoff = max(0., len(a)/sr - .24)
        level = 136 if after == "home" else 242
        bed = banks[track][(pos + indices) % len(banks[track])]
        gain = ramp(t, 0, .17, volume, 76)
        if track == after:
            gain += ramp(t, handoff, .31, 0, level - 76)
            x = bed * (gain/255.)**2
            pos += n
        else:
            gain += ramp(t, handoff, .3, 0, -76)
            x = bed * (gain/255.)**2
            incoming = indices - round(handoff*sr)
            x += banks[after][incoming % len(banks[after])] * (ramp(t, handoff, .3, 0, level)/255)**2
            pos = incoming[-1] + 1
        x[:len(a)] += a * (248/255.)**2
        sections.append(x)
        cues.extend([(key, cursor/sr), (after, (cursor+len(a))/sr)])
        cursor += n
        track, volume = after, level
    data = np.concatenate(sections)
    data *= min(1., 31500 / max(1., np.max(np.abs(data))))
    data[-sr//3:] *= np.linspace(1, 0, len(data[-sr//3:]))
    return Audio(sr, data, None, False), cues
