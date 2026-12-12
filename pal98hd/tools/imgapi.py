"""gpt-image 以图改图（中转站，OpenAI 兼容 /v1/images/edits）。地址与密钥来自环境变量 IMG_URL / IMG_KEY
（. ~/pal98-hd/.imgenv）。做法与红警高清管线 repaint.py 的 call_edit 相同。"""
import base64
import json
import os
import sys
import time
import urllib.request
import uuid

DEFAULT_MODEL = "gpt-image-2.6-flare"


def edit(png_bytes, prompt, size, model=DEFAULT_MODEL, refs=(), tries=3, mask=None):
    """mask：可选 PNG（RGBA，透明的地方让 AI 画，不透明的地方保持原样），用于扩画时锁住中间原图。"""
    url = os.environ["IMG_URL"].rstrip("/") + "/v1/images/edits"
    bnd = uuid.uuid4().hex
    parts = []
    for k, v in (("model", model), ("prompt", prompt), ("size", size), ("n", "1")):
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    field = "image[]" if refs else "image"
    for k, img in enumerate((png_bytes,) + tuple(refs)):
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="{field}"; filename="img{k}.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + img + b"\r\n")
    if mask is not None:
        parts.append(f'--{bnd}\r\nContent-Disposition: form-data; name="mask"; filename="mask.png"\r\n'
                     f'Content-Type: image/png\r\n\r\n'.encode() + mask + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    req = urllib.request.Request(url, data=b"".join(parts), headers={
        "Authorization": "Bearer " + os.environ["IMG_KEY"],
        "Content-Type": "multipart/form-data; boundary=" + bnd})
    last = None
    for attempt in range(tries):
        try:
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=400) as r:
                d = json.load(r)
            d0 = d["data"][0]
            if d0.get("b64_json"):
                raw = base64.b64decode(d0["b64_json"])
            else:
                with urllib.request.urlopen(d0["url"], timeout=300) as r:
                    raw = r.read()
            if raw[:8] != b"\x89PNG\r\n\x1a\n" and raw[:3] != b"\xff\xd8\xff":
                raise ValueError("返回内容不是图片")
            print(f"  AI 调用 {time.time() - t0:.0f} 秒", file=sys.stderr)
            return raw
        except Exception as e:
            last = e
            print("  图像接口失败，重试:", e, file=sys.stderr)
            time.sleep(5)
    raise SystemExit(f"图像接口连续失败: {last}")
