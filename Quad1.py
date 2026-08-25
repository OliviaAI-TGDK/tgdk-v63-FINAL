# Pseudocode for 3-bit retrieval
query_embedding = quantize_to_3bit(embed_model(query))
results = vector_db.search(query_embedding, k=5)
