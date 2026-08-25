from BFM import *
# Load QLoRA fine-tuned model and apply BFM
model_path = "./oliviaai_qlora_4bit"

quantized_llm = QuantizedLLM(model_path=model_path, bits=4) # use 4-bit NF4, 3-bit for fusion only
pipeline = DuoquadratalPipeline(
    embedding_model=QuantizedEmbeddingModel(bits=4),
    fusion_layer=BinaryFusionLayer(input_dim=4096, bits=3), # keep your 3-bit fusion
    llm=quantized_llm,
    memory_chain=MemoryChain(voice_system=None)
)
