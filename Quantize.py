from transformers import AutoModelForCausalLM, BitsAndBytesConfig

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4", # not fp4
    bnb_4bit_compute_dtype=torch.bfloat16,
    bnb_4bit_use_double_quant=True
)

model = AutoModelForCausalLM.from_pretrained(
    "./oliviaai_qlora_4bit_merged", # from merge.py
    quantization_config=bnb_config,
    device_map="auto"
)
# VRAM: 24B model = ~13GB on L40S — fits perfectly on Fly.io
