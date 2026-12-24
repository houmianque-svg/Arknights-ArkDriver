# -*- coding: utf-8 -*-
"""GIF -> 腰带帧序列: 10fps改15fps + 抠白底 + 全局裁剪放大 + 每动画角色区小帧 + JPG输出
输入: 项目下 downloads/anim/<名字>.gif
输出: sd-card/swire/anim/<名字>/f001.jpg ... + box.txt(屏幕偏移, 固件铺底色后只画角色区域)
PRTS导出的GIF无透明通道, 背景色(约242,242,242)直接烤在画面里:
用边缘泛洪只抠掉与边框连通的背景, 角色身上的浅色(白衣/高光)不受影响。
构图: 全部动画取角色包围盒全局并集+12%边距=统一裁剪框(定全局缩放, 各动画角色大小一致);
每动画再用自己的并集+边距裁出小帧(~190x220) -> 设备端解码量降~70%, 15fps有余量。"""
import os, sys
import re
import tempfile
import numpy as np
from PIL import Image, ImageSequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IN_DIR = os.path.join(ROOT, 'downloads', 'anim')
OUT_ROOT = os.path.join(ROOT, 'sd-card', 'swire', 'anim')
FPS = 15                    # 源GIF为30fps, 隔帧采样(设备端解码余量实测可承受15fps)
W, H = 320, 240
BG = (32, 26, 18)          # 深色底(近黑, 衬托角色); 可改角色主题色
QUALITY = 80
T_HARD = 30                # 与背景色差<此值 才允许被泛洪吞为背景
T_SOFT = 60                # 边缘带内按色差线性过渡出软alpha, 消白边
MARGIN = 0.12              # 全局裁剪框在角色并集外再留的边距比例
MARGIN_ANIM = 10           # 每动画裁剪框的边距(源px): 设备端只解码角色区域, 解码量降~70%


def remove_bg(img):
    """边缘泛洪抠背景 -> (已合成深色底的RGB图, 角色包围盒(x0,y0,x1,y1)或None)"""
    arr = np.asarray(img.convert('RGB'), dtype=np.int16)
    h, w = arr.shape[:2]
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    bg = np.median(border, axis=0)               # 背景色按边框中位数自动检测
    dist = np.abs(arr - bg).max(axis=2)
    bgish = dist < T_HARD
    flood = np.zeros((h, w), bool)               # 从四边泛洪
    for sl in [(0, slice(None)), (-1, slice(None)), (slice(None), 0), (slice(None), -1)]:
        flood[sl] = bgish[sl]
    while True:
        grow = flood.copy()
        grow[1:, :] |= flood[:-1, :]
        grow[:-1, :] |= flood[1:, :]
        grow[:, 1:] |= flood[:, :-1]
        grow[:, :-1] |= flood[:, 1:]
        grow &= bgish
        if grow.sum() == flood.sum():
            break
        flood = grow
    edge = flood.copy()                          # 背景1~2px邻域=抗锯齿带
    for _ in range(2):
        n = edge.copy()
        n[1:, :] |= edge[:-1, :]
        n[:-1, :] |= edge[1:, :]
        n[:, 1:] |= edge[:, :-1]
        n[:, :-1] |= edge[:, 1:]
        edge = n
    edge &= ~flood
    alpha = np.ones((h, w), np.float32)
    alpha[flood] = 0.0
    alpha[edge] = np.clip(dist[edge] / T_SOFT, 0.0, 1.0)
    fg = arr.astype(np.float32) * alpha[..., None]
    out = fg + np.array(BG, np.float32) * (1.0 - alpha[..., None])
    content = ~flood                             # 角色区域(含软边带)
    ys, xs = np.where(content)
    bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(ys) else None
    return Image.fromarray(out.astype(np.uint8)), bbox


# GIF内各帧按时长累计 -> 重采样到均匀10fps
def is_blank(img):
    """整帧接近纯背景(无角色)判定, 用于裁掉PRTS导出在动画前后录进去的空白帧"""
    a = np.asarray(img.convert('RGB'), dtype=np.int16)
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    bg = np.median(border, axis=0)
    return (np.abs(a - bg).max(axis=2) > 60).mean() < 0.005

def extract(path):
    im = Image.open(path)
    frames, t = [], 0.0
    for fr in ImageSequence.Iterator(im):
        dur = fr.info.get('duration', 100) or 100
        dur = max(dur, 33)      # 坏导出器写0~20ms帧时长会令总时长≈0→只出1帧; 按30fps下限兜底
        frames.append((t, fr.convert('RGB').copy()))
        t += dur
    while len(frames) > 1 and is_blank(frames[0][1]):     # 去头部空帧(Start登场前空白)
        frames.pop(0)
    while len(frames) > 1 and is_blank(frames[-1][1]):    # 去尾部空帧
        frames.pop()
    t0 = frames[0][0]
    frames = [(st - t0, img) for st, img in frames]       # 时间轴前移
    total = frames[-1][0]
    # 末帧也占一段时长, 取平均帧时长补上
    durs = [frames[i+1][0] - frames[i][0] for i in range(len(frames)-1)]
    total += (sum(durs) / len(durs)) if durs else 100
    if total < 100 or not frames:
        total = max(total, 1000)
        if not frames:
            return [], 0
    n_out = max(1, round(total / 1000 * FPS))
    out = []
    for k in range(n_out):
        tt = (k + 0.5) * (1000 / FPS)                # 帧中点时刻
        src = frames[0][1]
        for st, img in frames:
            if st * 1.0 <= tt:
                src = img
            else:
                break
        out.append(src)
    return out, total

def fit(img):
    r = min(W / img.width, H / img.height)
    nw, nh = max(1, round(img.width * r)), max(1, round(img.height * r))
    img = img.resize((nw, nh), Image.LANCZOS)
    canvas = Image.new('RGB', (W, H), BG)
    canvas.paste(img, ((W - nw) // 2, (H - nh) // 2))
    return canvas

def map_name(fname):
    """PRTS导出名 -> 固件目录名; 返回None=暂不使用"""
    if 'Skill_3_Begin' in fname: return 'skill3_begin'
    if 'Skill_3_Loop' in fname:  return 'skill3_loop'
    if 'Skill_3_End' in fname:   return 'skill3_end'
    if 'Skill_3_Idle' in fname:  return None           # 暂不用
    if 'Interact' in fname:      return 'interact'
    if 'Relax' in fname:         return None           # 暂不用
    if 'Attack' in fname:        return 'attack'
    if 'Die' in fname:           return 'die'
    if 'Start' in fname:         return 'start'
    if 'Idle' in fname:          return 'idle'
    return None

def process_role(jobs, out_root):
    """一个角色的全部动画 -> 统一裁剪输出. jobs=[(槽位名, [(图,bbox),...]), ...]
    返回每个槽位的摘要dict(槽位/帧数/画面尺寸/偏移/KB); 供CLI和素材工坊共用"""
    # -- 角色包围盒全局并集 + 边距 = 统一裁剪框(决定全局缩放) --
    x0 = y0 = 10**9; x1 = y1 = -1
    sw = sh = 0
    for _, rendered in jobs:
        for comp, bbox in rendered:
            sw, sh = comp.size
            if bbox:
                x0 = min(x0, bbox[0]); y0 = min(y0, bbox[1])
                x1 = max(x1, bbox[2]); y1 = max(y1, bbox[3])
    if x1 < 0:                                          # 全空兜底
        box = (0, 0, sw, sh)
    else:
        mx, my = (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
        box = (max(0, int(x0 - mx)), max(0, int(y0 - my)),
               min(sw, int(x1 + mx) + 1), min(sh, int(y1 + my) + 1))
    gw, gh = box[2] - box[0], box[3] - box[1]
    s = min(W / gw, H / gh)                             # 各动画共用同一缩放->角色大小一致
    offX, offY = int((W - gw * s) // 2), int((H - gh * s) // 2)
    print(f'统一裁剪框(源图{sw}x{sh}): {box}  缩放{s:.3f}')

    # -- 每动画自己的角色并集裁剪+缩放输出, 附box.txt(屏幕偏移) --
    # 帧只含角色区域(~190x220), 设备端铺底色后只画这一块, 解码量降~70%
    summary = []
    total_kb = 0
    for name, rendered in jobs:
        ax0 = ay0 = 10**9; ax1 = ay1 = -1
        for comp, bbox in rendered:
            if bbox:
                ax0 = min(ax0, bbox[0]); ay0 = min(ay0, bbox[1])
                ax1 = max(ax1, bbox[2]); ay1 = max(ay1, bbox[3])
        if ax1 < 0:
            abox = box                                  # 全空兜底=全局框
        else:
            abox = (max(box[0], int(ax0 - MARGIN_ANIM)), max(box[1], int(ay0 - MARGIN_ANIM)),
                    min(box[2], int(ax1 + MARGIN_ANIM) + 1), min(box[3], int(ay1 + MARGIN_ANIM) + 1))
        aw, ah = abox[2] - abox[0], abox[3] - abox[1]
        fw, fh = max(1, round(aw * s)), max(1, round(ah * s))
        sx = min(max(int(offX + (abox[0] - box[0]) * s), 0), W - fw)
        sy = min(max(int(offY + (abox[1] - box[1]) * s), 0), H - fh)
        if len(rendered) > 999:
            raise ValueError(f"{name} 超过固件支持的 999 帧，请缩短动画")
        d = os.path.join(out_root, name)
        os.makedirs(d, exist_ok=True)
        # 先把一段完整写入临时目录，转换失败时保留原帧和用户文件。
        with tempfile.TemporaryDirectory(dir=d, prefix=".frames-") as tmp:
            kb = 0
            for i, (comp, _) in enumerate(rendered, 1):
                p = os.path.join(tmp, f'f{i:03d}.jpg')
                comp.crop(abox).resize((fw, fh), Image.LANCZOS).save(p, 'JPEG', quality=QUALITY)
                size = os.path.getsize(p)
                if size > 65536:
                    raise ValueError(f"{name} 第 {i} 帧超过 64 KiB")
                kb += size
            with open(os.path.join(tmp, 'box.txt'), 'w') as bf:
                bf.write(f'{sx} {sy} {fw} {fh}\n')
            for new in os.listdir(tmp):
                os.replace(os.path.join(tmp, new), os.path.join(d, new))
            for old in os.listdir(d):
                if re.fullmatch(r'f\d{3}\.jpg', old, re.I) and int(old[1:4]) > len(rendered):
                    os.remove(os.path.join(d, old))
        total_kb += kb
        info = dict(slot=name, frames=len(rendered), secs=round(len(rendered) / FPS, 1),
                    w=fw, h=fh, x=sx, y=sy, kb=kb // 1024)
        summary.append(info)
        print(f'{name:14s} {len(rendered):3d}帧/{info["secs"]}s  画面{fw}x{fh}@({sx},{sy})  {kb//1024}KB')
    print(f'== 完成, 共 {total_kb//1024}KB ==')
    return summary


def main():
    if not os.path.isdir(IN_DIR):
        print('输入目录不存在:', IN_DIR); return
    gifs = [f for f in os.listdir(IN_DIR) if f.lower().endswith('.gif')]
    if not gifs:
        print('目录里没有gif'); return

    # -- 第1遍: 解析+抠背景, 缓存结果并记录每帧角色包围盒 --
    jobs = []
    for gf in sorted(gifs):
        name = map_name(gf)
        if name is None:
            print(f'{gf}: 暂不映射, 跳过'); continue
        frames, total_ms = extract(os.path.join(IN_DIR, gf))
        if not frames:
            print(f'{gf}: 无法解析, 跳过'); continue
        rendered = [remove_bg(img) for img in frames]
        jobs.append((name, rendered))

    process_role(jobs, OUT_ROOT)

if __name__ == '__main__':
    main()
