# -*- coding: utf-8 -*-
"""ComfyUI API 客户端：Qwen-Image 2.1 (GGUF) 出图 / 编辑，Wan2.2 TI2V I2V（备用）。"""
import json, os, shutil, time, urllib.request, urllib.error, urllib.parse, uuid
from pathlib import Path

SRV = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
COMFY = Path(r"D:\@kaifa\ComfyUI\ComfyUI")
CANVAS = "canvas_1536x864.png"          # 1536x864 空画布，只用来定尺寸
UNET = "qwen-image-2.1-Q4_K_M.gguf"
CLIP = "qwen3vl_8b_w4a8.safetensors"
VAE = "qwen_image_2.1_vae_bf16.safetensors"


def wait_ready(timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(f"{SRV}/system_stats", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(5)
    return False


def _post(payload):
    req = urllib.request.Request(SRV + "/prompt",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())["prompt_id"]


def push_input(path: Path) -> str:
    """把参考图放进 ComfyUI/input，返回可直接给 LoadImage 用的文件名。"""
    inp = COMFY / "input"
    inp.mkdir(parents=True, exist_ok=True)
    name = f"tupian_{path.stem}{path.suffix.lower()}"
    dest = inp / name
    if (not dest.exists()) or dest.stat().st_mtime < path.stat().st_mtime:
        shutil.copyfile(path, dest)
    return name


def build_qwen(prompt, negative, seed, prefix, steps=26, cfg=1.5, shift=3.1,
               refs=None, canvas=CANVAS):
    """refs: 参考图文件名列表（最多 4 张，第一张决定画布尺寸）。"""
    ref_list = list(refs) if refs else [canvas]
    wf = {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": UNET}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": CLIP, "type": "qwen_image"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": shift}},
    }
    images = {}
    for i, rf in enumerate(ref_list[:4], start=1):
        node = str(20 + i)
        wf[node] = {"class_type": "LoadImage", "inputs": {"image": rf, "upload": "image"}}
        images[f"images.image_{i}"] = [node, 0]
    wf["7"] = {"class_type": "TextEncodeQwenImage21", "inputs": dict(
        {"clip": ["2", 0], "prompt": prompt, "negative_prompt": negative,
         "vae": ["3", 0], "resolution": 0}, **images)}
    wf["8"] = {"class_type": "KSampler", "inputs": {
        "model": ["4", 0], "seed": seed, "steps": steps, "cfg": cfg,
        "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
        "positive": ["7", 0], "negative": ["7", 1], "latent_image": ["7", 2]}}
    wf["9"] = {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}}
    wf["10"] = {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}}
    return wf


def run(wf, timeout=900, quiet=False):
    """提交并等待，返回 (subfolder, filename, seconds)。"""
    pid = _post({"prompt": wf, "client_id": str(uuid.uuid4())})
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(3)
        try:
            with urllib.request.urlopen(f"{SRV}/history/{pid}", timeout=10) as r:
                h = json.loads(r.read())
        except Exception:
            continue
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                msgs = st.get("messages", [])
                raise RuntimeError(f"ComfyUI 执行失败: {str(msgs)[:300]}")
            for out in h[pid].get("outputs", {}).values():
                for im in out.get("images", []):
                    return im.get("subfolder", ""), im.get("filename"), time.time() - t0
    raise TimeoutError("出图超时")


def fetch(subfolder, filename, dest: Path):
    url = f"{SRV}/view?filename={urllib.parse.quote(filename)}&subfolder={urllib.parse.quote(subfolder)}&type=output"
    with urllib.request.urlopen(url, timeout=60) as r:
        dest.write_bytes(r.read())
    return dest


# ---- Wan2.2 TI2V-5B（备用，hero 镜头）----
def build_wan_i2v(image_name, prompt, negative, seed, prefix, steps=20, cfg=5.0,
                  width=832, height=480, length=49):
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-TI2V-5B-Q4_K_M.gguf"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
        "4": {"class_type": "LoadImage", "inputs": {"image": image_name, "upload": "image"}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": negative}},
        "7": {"class_type": "WanImageToVideo", "inputs": {
            "positive": ["5", 0], "negative": ["6", 0], "vae": ["3", 0],
            "start_image": ["4", 0], "width": width, "height": height,
            "length": length, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "seed": seed, "steps": steps, "cfg": cfg,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0,
            "positive": ["7", 0], "negative": ["7", 1], "latent_image": ["7", 2]}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}},
    }
