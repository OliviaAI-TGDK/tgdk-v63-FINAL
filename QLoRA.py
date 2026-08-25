"""
QLoRA.py - Final production for OliviaAI BFM
- Base: Mistral-Small-3.2-24B (trainable, fits 1x A100 80GB)
- Teacher for later: Mistral-Large-3-675B
- Loads ALL 11 training sets: train.jsonl + train1-10.jsonl + trainex.jsonl
- Saves to ./oliviaai_qlora_4bit for BFM.py + Fly.io
"""
import glob, json, torch
from datasets import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, TrainingArguments, Trainer, DataCollatorForLanguageModeling
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

MODEL_NAME = "mistralai/Mistral-Small-3.2-24B-Instruct-2506"
TRAIN_FILES = glob.glob("train*.jsonl")
OUTPUT_DIR = "./oliviaai_qlora_4bit"

print(f"Found {len(TRAIN_FILES)} files -> {TRAIN_FILES}")

def load_all_jsonl():
    rows = []
    for fp in TRAIN_FILES:
        with open(fp, encoding='utf-8') as f:
            for line in f:
                line=line.strip()
                if not line: continue
                try:
                    j = json.loads(line)
                    # Auto-detect your 11 file formats
                    if "text" in j and len(j["text"])>20:
                        rows.append({"text": j["text"]})
                    elif "input" in j and "output" in j:
                        rows.append({"text": f"<s>[INST] {j['input']} [/INST] {j['output']} </s>"})
                    elif "instruction" in j:
                        rows.append({"text": f"<s>[INST] {j['instruction']} {j.get('input','')} [/INST] {j.get('output','')} </s>"})
                    elif "prompt" in j and "completion" in j:
                        rows.append({"text": f"<s>[INST] {j['prompt']} [/INST] {j['completion']} </s>"})
                except Exception as e:
                    continue
    print(f"Loaded {len(rows)} training examples from 11 sets")
    if len(rows)==0:
        raise ValueError("No valid data found in train*.jsonl - check file formats")
    return Dataset.from_list(rows)

# --- Load 4-bit base ---
bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16, # was float16 - use bfloat16 for Mistral 3
    bnb_4bit_use_double_quant=True
)

model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    quantization_config=bnb_config,
    device_map="auto",
    trust_remote_code=True
)
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
tokenizer.pad_token = tokenizer.eos_token
tokenizer.padding_side = "right"

model = prepare_model_for_kbit_training(model)

lora_config = LoraConfig(
    r=64, # was 8 - too low for OliviaAI personality
    lora_alpha=128,
    target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"], # was only 4 - need all 7 for Mistral
    lora_dropout=0.05,
    bias="none",
    task_type="CAUSAL_LM"
)
model = get_peft_model(model, lora_config)
model.print_trainable_parameters() # should be ~ 2-3% of 24B

# --- Dataset ---
dataset = load_all_jsonl()

def tokenize_fn(examples):
    return tokenizer(examples["text"], truncation=True, max_length=2048)

tokenized = dataset.map(tokenize_fn, batched=True, remove_columns=["text"])

training_args = TrainingArguments(
    output_dir=OUTPUT_DIR,
    per_device_train_batch_size=1, # 24B needs 1
    gradient_accumulation_steps=16, # effective batch 16
    learning_rate=2e-5,
    num_train_epochs=2, # was 3 - 2 is enough for 11 sets
    bf16=True,
    save_steps=200,
    logging_steps=10,
    optim="paged_adamw_8bit",
    save_total_limit=2,
    report_to="none"
)

# Use proper collator, not your manual lambda that expected input_ids
data_collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)

trainer = Trainer(
    model=model,
    args=training_args,
    train_dataset=tokenized,
    data_collator=data_collator,
)

print("Starting QLoRA training on 11 sets...")
trainer.train()

model.save_pretrained(OUTPUT_DIR)
tokenizer.save_pretrained(OUTPUT_DIR)
print(f"Saved QLoRA to {OUTPUT_DIR}")
print(f"Next: python BFM.py (will auto-load {OUTPUT_DIR}) or python destill.py to distill from Large 3 675B")# --- Step 1: QLoRA Fine-Tuning ---
def fine_tune_oliviaai_with_qlora(output_dir=OUTPUT_DIR):
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
    )
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True
    )
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    tokenizer.pad_token = tokenizer.eos_token

    model = prepare_model_for_kbit_training(model)
    lora_config = LoraConfig(
        r=64, # was 8 — too low for OliviaAI personality
        lora_alpha=128,
        target_modules=["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"],
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM"
    )
    model = get_peft_model(model, lora_config)

    dataset = load_all_training_sets()
    
    def tokenize_fn(examples):
        return tokenizer(examples["text"], truncation=True, max_length=2048, padding="max_length")

    tokenized = dataset.map(tokenize_fn, batched=True)

    args = TrainingArguments(
        output_dir=output_dir,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=8,
        num_train_epochs=2,
        bf16=True,
        logging_steps=10,
        save_steps=500,
        optim="paged_adamw_8bit"
    )
    trainer = Trainer(model=model, args=args, train_dataset=tokenized, tokenizer=tokenizer)
    trainer.train()

    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)
    return model, tokenizer

# --- Step 2: Quantize to 3-bit and Integrate with BFM ---
def build_oliviaai_bfm_pipeline(qlora_model_path: str):
    # DO NOT re-quantize every param with quantize_tensor — breaks LoRA
    # Use the QuantizedLLM class that handles merging properly
    print(f"Building BFM pipeline from {qlora_model_path}")

    embedding_model = QuantizedEmbeddingModel(bits=4)
    fusion_layer = BinaryFusionLayer(input_dim=4096, bits=3) # 4096 for Mistral, keep your 3-bit fusion here
    quantized_llm = QuantizedLLM(model_path=qlora_model_path, base_model=BASE_MODEL, bits=4, use_qlora_adapter=True)
    memory_chain = MemoryChain(voice_system=None)

    # Build vector DB from all 11 sets if not exists
    if not os.path.exists("./oliviaai_vector_db/index.faiss"):
        docs = []
        for f in TRAIN_FILES:
            with open(f) as fd:
                for line in fd:
                    try:
                        j = json.loads(line)
                        docs.append(j.get("text") or j.get("output") or "")
                    except: pass
        embedding_model.build_vector_db(docs[:50000])

    pipeline = DuoquadratalPipeline(
        embedding_model=embedding_model,
        fusion_layer=fusion_layer,
        llm=quantized_llm,
        memory_chain=memory_chain
    )
    return pipeline

# --- Main Execution ---
if __name__ == "__main__":
    import os
    if not os.path.exists(OUTPUT_DIR):
        fine_tune_oliviaai_with_qlora()

    pipeline = build_oliviaai_bfm_pipeline(OUTPUT_DIR)

    for query in ["Explain the Mobius Dot in TGDK.", "How does Keldra's voice system interact with OliviaAI?"]:
        result = pipeline.run(query)
        print(f"\nQuery: {query}\nOutput: {result['output'][:500]}...\n")    # ... (Add your fine-tuning code here)

    # Save QLoRA model
    model.save_pretrained(output_dir)
    tokenizer.save_pretrained(output_dir)
    return model, tokenizer

# --- Step 2: Quantize to 3-bit and Integrate with BFM ---
def build_oliviaai_bfm_pipeline(qlora_model_path: str):
    # Load QLoRA model
    model = AutoModelForCausalLM.from_pretrained(qlora_model_path, device_map="auto")
    tokenizer = AutoTokenizer.from_pretrained(qlora_model_path)

    # Quantize to 3-bit
    for name, param in model.named_parameters():
        param.data = quantize_tensor(param.data, bits=3)

    # Initialize BFM components
    embedding_model = QuantizedEmbeddingModel(bits=3)
    fusion_layer = BinaryFusionLayer(input_dim=768, bits=3)
    quantized_llm = QuantizedLLM(model_name=qlora_model_path, bits=3)
    memory_chain = MemoryChain(voice_system=None)  # Replace with Keldra

    # Build pipeline
    pipeline = DuoquadratalPipeline(
        embedding_model=embedding_model,
        fusion_layer=fusion_layer,
        llm=quantized_llm,
        memory_chain=memory_chain
    )
    return pipeline

# --- Main Execution ---
if __name__ == "__main__":
    # Step 1: Fine-tune with QLoRA
    fine_tune_oliviaai_with_qlora("oliviaai_corpus.jsonl")

    # Step 2: Build BFM pipeline
    pipeline = build_oliviaai_bfm_pipeline("./oliviaai_qlora")

    # Step 3: Test
    test_queries = [
        "Explain the Mobius Dot in TGDK.",
        "How does Keldra's voice system interact with OliviaAI?",
    ]
    for query in test_queries:
        result = pipeline.run(query)
        print(f"Query: {query}\nOutput: {result['output']}\n")
