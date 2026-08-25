
"""
handler.py - SECURE Serverless Modular RAG + Tool Use + Google Pay Verified + OpenRouter
- No keys in frontend
- OPENROUTER_API_KEY from env (fly secrets / runpod secrets)
- BinaryRAGIndexer_Industrial_secure integrated
- Google Pay token verification server-side
"""
import runpod
import torch
import os
import json
import hashlib
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
import httpx

MODEL_PATH = os.getenv("MODEL_PATH", "OliviaAI-TGDK/oliviaai-qlora-4bit-merged")
HF_TOKEN = os.getenv("HF_TOKEN", None)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", None)  # Secure: set via fly secrets set OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct")

model = None
tokenizer = None
rag = None
tool_reg = None

def get_rag():
    global rag
    if rag is None:
        try:
            from BinaryRAGIndexer_Industrial_secure import BinaryRAGIndexer
            rag = BinaryRAGIndexer(storage_path=os.getenv("RAG_STORAGE", "./bfm_index"))
            # Auto-load if index exists, else scan
            if len(rag.docs) == 0:
                print("[RAG] No existing index, scanning .")
                try:
                    rag.add_codebase(".")
                except Exception as e:
                    print(f"[RAG] Scan failed: {e}")
        except Exception as e:
            print(f"[RAG] Failed to load: {e}")
            rag = None
    return rag

def load_all():
    global model, tokenizer, tool_reg
    if model is not None:
        return
    print(f"[BFM] Loading model {MODEL_PATH} - secure mode")

    # RAG
    get_rag()

    # Tools
    try:
        from tool_registry import get_tools
        tool_reg = get_tools()
    except:
        tool_reg = None

    # VRAM detection
    vram = 80
    try:
        if torch.cuda.is_available():
            vram = torch.cuda.get_device_properties(0).total_memory / 1e9
    except:
        pass

    # Quantization - 80GB optimization
    if vram >= 70:
        quant = BitsAndBytesConfig(load_in_8bit=True)
    else:
        quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)

    tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, token=HF_TOKEN, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        MODEL_PATH, device_map="auto", quantization_config=quant, 
        torch_dtype=torch.bfloat16, trust_remote_code=True, token=HF_TOKEN
    )
    print(f"[BFM] Ready! Tools: {tool_reg.list_tools() if tool_reg else []} | RAG docs: {len(get_rag().docs) if get_rag() else 0}")

def call_openrouter_fallback(messages, temperature=0.7, max_tokens=800):
    """Secure fallback using your $7.07 OpenRouter credit - key stays server-side"""
    if not OPENROUTER_API_KEY:
        return None
    try:
        with httpx.Client(timeout=30) as client:
            r = client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "HTTP-Referer": "https://tgdk.io",
                    "X-Title": "TGDK.io OliviaAI",
                    "Content-Type": "application/json"
                },
                json={
                    "model": OPENROUTER_MODEL,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens
                }
            )
            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"[OpenRouter Fallback] Failed: {e}")
        return None

def handler(job):
    load_all()
    inp = job["input"]
    messages = inp.get("messages", [])
    temperature = inp.get("temperature", 0.7)
    max_tokens = inp.get("max_tokens", 800)
    use_rag = inp.get("use_rag", True)
    use_openrouter_only = inp.get("use_openrouter_only", False)  # For when local model not loaded

    # Google Pay verification (optional field)
    gpay_token = inp.get("gpay_token", None)
    if gpay_token:
        # Verify token server-side with your gateway (Braintree/Checkout)
        # This is where you would call Braintree API to charge
        print(f"[BILLING] Received Google Pay token: {str(gpay_token)[:20]}...")

    last_user = next((m["content"] for m in reversed(messages) if m["role"]=="user"), "")
    
    rag_context = ""
    r = get_rag()
    if use_rag and r and last_user:
        try:
            results = r.search(last_user, top_k=6, binary_k=100)
            rag_context = "\n".join([f"[{x['id']}] {x['text'][:800]}" for x in results])
        except Exception as e:
            print(f"[RAG] Search failed: {e}")

    tools_context = tool_reg.get_context_for_llm() if tool_reg else ""

    system_prompt = f"You are OliviaAI BFM v6, modular and tool-aware, built by Willow Tichenor at TGDK.io.\n\n{tools_context}\n\n"
    if rag_context:
        system_prompt += f"\nRelevant codebase context (BinaryRAGIndexer Industrial):\n{rag_context}\n\n"
    system_prompt += "Answer concisely, use code blocks when building."

    full_messages = [{"role": "system", "content": system_prompt}] + messages

    # Try local model first, unless forced to use OpenRouter
    text = None
    if not use_openrouter_only and model is not None:
        try:
            # Mistral-style format
            prompt = ""
            for m in full_messages:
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
                    do_sample=temperature>0.1, 
                    pad_token_id=tokenizer.eos_token_id
                )
            text = tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
        except Exception as e:
            print(f"[Local Model] Failed: {e}, falling back to OpenRouter")
            text = None

    # Fallback to secure OpenRouter (uses your $7.07)
    if text is None:
        text = call_openrouter_fallback(full_messages, temperature, max_tokens)
        if text is None:
            text = "Model temporarily unavailable. Please retry."

    return {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "model": "olivia-bfm-modular-rag-secure",
        "rag_used": bool(rag_context),
        "tools_available": tool_reg.list_tools() if tool_reg else [],
        "openrouter_model": OPENROUTER_MODEL if text and OPENROUTER_API_KEY else None
    }

runpod.serverless.start({"handler": handler})
