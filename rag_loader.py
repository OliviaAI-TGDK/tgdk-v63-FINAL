"""
rag_loader.py - True Modular RAG for OliviaAI BFM
Watches BFM repo + OliviaAI-SO repo, chunks .py/.md/.jsonl, embeds with e5-mistral, FAISS.
Olivia can infer and reference any file you add.
"""
import os
import hashlib
from pathlib import Path
from typing import List, Dict
import faiss
import pickle

# Configurable repo paths - add more via ENV
REPO_PATHS = os.getenv("RAG_REPOS", "./,./OliviaAI-SO").split(",")  # comma separated
INDEX_PATH = os.getenv("RAG_INDEX_PATH", "./rag_index.faiss")
META_PATH = os.getenv("RAG_META_PATH", "./rag_meta.pkl")
EMBED_MODEL_NAME = os.getenv("EMBED_MODEL", "intfloat/e5-mistral-7b-instruct")
CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "200"))

# File types Olivia can learn from
ALLOWED_EXTS = {".py", ".md", ".jsonl", ".json", ".txt", ".yaml", ".toml"}

class ModularRAG:
    def __init__(self):
        self.embed_model = None
        self.index = None
        self.metas = []  # list of {path, content, hash}
        self._load_embed()
        self._load_or_build()

    def _load_embed(self):
        try:
            from sentence_transformers import SentenceTransformer
            print(f"[RAG] Loading embed model {EMBED_MODEL_NAME}")
            self.embed_model = SentenceTransformer(EMBED_MODEL_NAME)
        except Exception as e:
            print(f"[RAG] Embed model failed: {e}, using fallback")
            self.embed_model = None

    def _chunk_file(self, text: str, path: str) -> List[Dict]:
        chunks = []
        # Smart chunking: keep functions/classes together for .py
        if path.endswith(".py"):
            # split by def/class
            parts = []
            current = []
            for line in text.split("\n"):
                if line.startswith("def ") or line.startswith("class ") or line.startswith("async def "):
                    if current:
                        parts.append("\n".join(current))
                    current = [line]
                else:
                    current.append(line)
            if current:
                parts.append("\n".join(current))
            # further chunk large parts
            for part in parts:
                for i in range(0, len(part), CHUNK_SIZE):
                    chunks.append({"path": path, "content": part[i:i+CHUNK_SIZE], "hash": hashlib.md5(part[i:i+CHUNK_SIZE].encode()).hexdigest()[:8]})
        else:
            for i in range(0, len(text), CHUNK_SIZE-CHUNK_OVERLAP):
                chunks.append({"path": path, "content": text[i:i+CHUNK_SIZE], "hash": hashlib.md5(text[i:i+CHUNK_SIZE].encode()).hexdigest()[:8]})
        return chunks

    def scan_repos(self) -> List[Dict]:
        all_chunks = []
        for repo in REPO_PATHS:
            rp = Path(repo.strip())
            if not rp.exists():
                print(f"[RAG] Repo not found: {rp}")
                continue
            print(f"[RAG] Scanning {rp}...")
            for ext in ALLOWED_EXTS:
                for f in rp.rglob(f"*{ext}"):
                    # skip hidden, __pycache__, .git, node_modules, dist
                    if any(x in str(f) for x in [".git", "__pycache__", "node_modules", "dist", ".faiss", "rag_index"]):
                        continue
                    try:
                        text = f.read_text(encoding="utf-8", errors="ignore")
                        if len(text) < 50:
                            continue
                        all_chunks.extend(self._chunk_file(text, str(f)))
                    except Exception as e:
                        continue
        print(f"[RAG] Total chunks: {len(all_chunks)}")
        return all_chunks

    def _load_or_build(self):
        if os.path.exists(INDEX_PATH) and os.path.exists(META_PATH):
            try:
                self.index = faiss.read_index(INDEX_PATH)
                with open(META_PATH, "rb") as f:
                    self.metas = pickle.load(f)
                print(f"[RAG] Loaded existing index: {self.index.ntotal} vectors")
                return
            except Exception as e:
                print(f"[RAG] Failed to load index: {e}")
        self.rebuild()

    def rebuild(self):
        chunks = self.scan_repos()
        if not chunks or not self.embed_model:
            print("[RAG] No chunks or no embed model")
            return
        texts = [f"passage: {c['content']}" for c in chunks]  # e5-mistral needs prefix
        print(f"[RAG] Embedding {len(texts)} chunks...")
        embeddings = self.embed_model.encode(texts, show_progress_bar=True, batch_size=16)
        import numpy as np
        embeddings = np.array(embeddings).astype("float32")
        faiss.normalize_L2(embeddings)
        self.index = faiss.IndexFlatIP(embeddings.shape[1])
        self.index.add(embeddings)
        self.metas = chunks
        faiss.write_index(self.index, INDEX_PATH)
        with open(META_PATH, "wb") as f:
            pickle.dump(self.metas, f)
        print(f"[RAG] Built and saved index: {self.index.ntotal}")

    def search(self, query: str, k=6) -> str:
        if not self.index or not self.embed_model:
            return ""
        try:
            q_emb = self.embed_model.encode([f"query: {query}"], show_progress_bar=False)
            import numpy as np
            q_emb = np.array(q_emb).astype("float32")
            faiss.normalize_L2(q_emb)
            scores, ids = self.index.search(q_emb, k)
            results = []
            for score, idx in zip(scores[0], ids[0]):
                if idx == -1:
                    continue
                meta = self.metas[idx]
                results.append(f"[Source: {meta['path']} | score {score:.2f}]\n{meta['content'][:1200]}")
            return "\n\n---\n\n".join(results)
        except Exception as e:
            print(f"[RAG] Search error: {e}")
            return ""

# Singleton
RAG = None
def get_rag():
    global RAG
    if RAG is None:
        RAG = ModularRAG()
    return RAG

if __name__ == "__main__":
    rag = ModularRAG()
    print(rag.search("quantum sdk toolkit", k=3))
