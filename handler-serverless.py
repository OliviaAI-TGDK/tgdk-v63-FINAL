"""
handler.py - RunPod Serverless for OliviaAI BFM Large (A100 80GB)
Fits: 24B 8-bit, 70B 4-bit, auto-detect VRAM
"""
import runpod
import torch
import os
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

# --- Config ---
MODEL_PATH = os.getenv("MODEL_PATH", "OliviaAI-TGDK/oliviaai-qlora-4bit-merged")
# For HF private model, set HF_TOKEN in RunPod Secrets
HF_TOKEN = os.getenv("HF_TOKEN", None)

model = None
tokenizer = None

def load_model():
    global model, tokenizer
    if model is not None:
        return
    print(f"[BFM Serverless] Loading {MODEL_PATH}")
    vram = 80
    try:
        if torch.cuda.is_available():
            vram = torch.cuda.get_device_properties(0).total_memory / 1e9
    except:
        pass
    print(f"[BFM] VRAM: {vram}GB")

    # Quant config for serverless (80GB workers)
    if vram >= 75:
        quant = BitsAndBytesConfig(load_in_8bit=True)  # 24B max quality
    else:
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)

    tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, token=HF_TOKEN, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        MODEL_PATH,
        device_map="auto",
        quantization_config=quant,
        torch_dtype=torch.bfloat16,
        trust_remote_code=True,
        token=HF_TOKEN,
    )
    print("[BFM] Model loaded!")

def handler(job):
    load_model()
    inp = job["input"]
    messages = inp.get("messages", [])
    temperature = inp.get("temperature", 0.7)
    max_tokens = inp.get("max_tokens", 512)

    # Mistral instruct format
    prompt = ""
    for m in messages:
        if m["role"] == "system":
            prompt += f"<s>[INST] <<SYS>>\n{m['content']}\n<</SYS>>\n\n"
        elif m["role"] == "user":
            prompt += f"{m['content']} [/INST]"
        elif m["role"] == "assistant":
            prompt += f" {m['content']} </s>"
    if not prompt.endswith("[/INST]"):
        prompt += " [/INST]"

    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_tokens,
            temperature=temperature,
            do_sample=temperature > 0.1,
            pad_token_id=tokenizer.eos_token_id,
        )
    text = tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "model": "olivia-bfm-large"
    }

runpod.serverless.start({"handler": handler})
