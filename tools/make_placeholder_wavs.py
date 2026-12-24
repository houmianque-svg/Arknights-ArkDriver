# -*- coding: utf-8 -*-
"""生成腰带占位音效 WAV (16bit PCM 单声道 22050Hz), 正式素材到位后直接替换同名文件"""
import math, struct, wave, os

SR = 22050
OUT = os.path.join(os.path.dirname(__file__), "..", "sd-card")

def write_wav(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s * 32767 * 0.85)))) for s in samples))

def env(t, dur, a=0.01, r=0.08):
    if t < a: return t / a
    if t > dur - r: return max(0, (dur - t) / r)
    return 1.0

def sweep(f0, f1, dur, vol=0.8):
    out, ph = [], 0.0
    n = int(SR * dur)
    for i in range(n):
        t = i / SR
        f = f0 + (f1 - f0) * t / dur
        ph += 2 * math.pi * f / SR
        out.append(vol * env(t, dur) * math.sin(ph))
    return out

def beeps(freq, on, off, count, vol=0.8):
    out = []
    for _ in range(count):
        n = int(SR * on)
        for i in range(n):
            t = i / SR
            out.append(vol * env(t, on, 0.01, 0.03) * math.sin(2 * math.pi * freq * t))
        out += [0.0] * int(SR * off)
    return out

def noise_burst(dur, vol=0.5):
    import random
    random.seed(7)
    n = int(SR * dur)
    return [vol * env(i / SR, dur) * (random.random() * 2 - 1) for i in range(n)]

FILES = {
    "standby.wav":    beeps(1320, 0.09, 0.05, 2),                            # 待机 滴滴
    "confirm1.wav":   beeps(1760, 0.08, 0.04, 2),                            # 确认 高音双响
    "transform.wav":  sweep(400, 900, 1.0) + beeps(1320, 0.09, 0.05, 2),     # 上升铺垫+确认滴滴
    "attackA.wav":    beeps(980, 0.08, 0.05, 1),                            # A键 短高音
    "attackB.wav":    beeps(740, 0.08, 0.05, 2),                            # B键 中音双响
    "attackC.wav":    beeps(1240, 0.10, 0.04, 3),                           # C键 高音三连
    "finisher1.wav":  sweep(1300, 320, 1.3) + noise_burst(0.35),            # 必杀1: 下冲+爆点
    "finisher2.wav":  sweep(500, 1500, 0.7) + noise_burst(0.25),            # 必杀2: 上冲+爆点
    "voice1.wav":     beeps(880, 0.12, 0.06, 3),                            # 高音三连
    "voice2.wav":     beeps(620, 0.25, 0.10, 2),                            # 低音两连
    "release.wav":    sweep(600, 180, 0.8),                                 # 收尾下滑
    "error.wav":      beeps(220, 0.15, 0.08, 2, 0.9),                       # 低鸣双响
}

def generate_examples(output):
    for char_dir in ["amiya", "kaltsit", "exusiai"]:
        d = os.path.join(output, char_dir)
        os.makedirs(d, exist_ok=True)
        for name in ["standby", "confirm1", "transform", "attackA", "attackB", "attackC",
                     "finisher1", "finisher2", "voice1", "voice2", "release"]:
            write_wav(os.path.join(d, name + ".wav"), FILES[name + ".wav"])
        print("生成", char_dir, "11个占位音效")
    write_wav(os.path.join(output, "error.wav"), FILES["error.wav"])
    print("生成 error.wav")


if __name__ == "__main__":
    generate_examples(OUT)
