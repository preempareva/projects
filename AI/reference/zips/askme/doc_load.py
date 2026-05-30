import os
import glob
import redis
import numpy as np
import subprocess
import time
from docx import Document
from dotenv import load_dotenv
from PyPDF2 import PdfReader
from sentence_transformers import SentenceTransformer
import json
import pandas as pd  # <-- Excel support

# --- RediSearch Imports for Indexing (CORRECTED CASING) ---
from redis.commands.search.index_definition import IndexDefinition, IndexType
from redis.commands.search.field import VectorField, TextField
from redis.exceptions import ResponseError

# === Configuration Constants ===
INDEX_NAME = "idx:document_vectors"
VECTOR_FIELD_NAME = "embedding"
TEXT_FIELD_NAME = "text"
MODEL_NAME = "all-MiniLM-L6-v2"
VECTOR_DIM = 384
EXPIRY_SECONDS = 26 * 24 * 60 * 60  # 26 days

# === Load environment ===
load_dotenv()

# ===========================================================
# === Redis Docker Auto-Start Fallback ======================
# ===========================================================
def ensure_redis_running():
    host = os.getenv("REDIS_HOST")
    port = int(os.getenv("REDIS_PORT"))
    db = int(os.getenv("REDIS_DB"))

    try:
        test_client = redis.StrictRedis(host=host, port=port, db=db)
        test_client.ping()
        print("✅ Redis is already running.")
        return
    except Exception:
        print("⚠️ Redis not reachable. Trying to start Docker container...")

    try:
        # Check if container exists
        status = subprocess.getoutput(
            "docker ps -a --filter name=redis-stack-server --format '{{.Status}}'"
        )

        if status:
            print("🔄 Starting existing redis container...")
            subprocess.run(["docker", "start", "redis-stack-server"])
        else:
            print("📦 Creating new redis container with restart=always...")
            subprocess.run([
                "docker", "run", "-d",
                "--name", "redis-stack-server",
                "--restart=always",
                "-p", "6379:6379",
                "-v", "redis_data:/data",
                "redis/redis-stack-server:latest"
            ])

        time.sleep(3)

        # Check again
        test_client = redis.StrictRedis(host=host, port=port, db=db)
        test_client.ping()

        print("🚀 Redis started successfully.")

    except Exception as e:
        print("❌ Failed to start Redis:", e)
        exit(1)

# === Ensure Redis is running **
ensure_redis_running()

# === Redis setup ===
redis_client = redis.StrictRedis(
    host=os.getenv("REDIS_HOST"),
    port=int(os.getenv("REDIS_PORT")),
    db=int(os.getenv("REDIS_DB"))
)

# === Embedding model ===
model = SentenceTransformer(MODEL_NAME)

# --- Helper: Check if RediSearch index exists ---
def index_exists(index_name):
    try:
        redis_client.ft(index_name).info()
        return True
    except ResponseError:
        return False

# --- Read .docx safely ---
def read_docx(path):
    try:
        doc = Document(path)
        return "\n".join(p.text.strip() for p in doc.paragraphs if p.text.strip())
    except Exception as e:
        print(f"[Error reading {path}] {e}")
        return ""

# --- Read .pdf safely ---
def read_pdf(path):
    try:
        text = ""
        reader = PdfReader(path)
        for page in reader.pages:
            content = page.extract_text()
            if content:
                text += "\n" + content.strip()
        return text.strip()
    except Exception as e:
        print(f"[Error reading {path}] {e}")
        return ""

# --- Read .xlsx safely ---
def read_excel(path):
    try:
        df = pd.read_excel(path)
        text = ""
        text += " | ".join(df.columns) + "\n"
        for _, row in df.iterrows():
            text += " | ".join(str(v) for v in row.values) + "\n"
        return text.strip()
    except Exception as e:
        print(f"[Error reading Excel {path}] {e}")
        return ""

# --- Read .txt safely ---
def read_txt(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except Exception as e:
        print(f"[Error reading TXT {path}] {e}")
        return ""

# --- Unified file reader ---
def read_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return read_docx(path)
    elif ext == ".pdf":
        return read_pdf(path)
    elif ext == ".xlsx":
        return read_excel(path)
    elif ext == ".txt":
        return read_txt(path)
    return ""

# --- Chunk text ---
def chunk_text(text, chunk_size=1000, overlap=200):
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        chunk = text[start:end]
        chunks.append(chunk.strip())
        start += chunk_size - overlap
    return [c for c in chunks if c]

# --- Create index ---
def create_redis_index():
    try:
        redis_client.ft(INDEX_NAME).dropindex(delete_documents=True)
    except ResponseError:
        pass

    schema = (
        TextField(TEXT_FIELD_NAME),
        VectorField(
            VECTOR_FIELD_NAME,
            "HNSW",
            {"TYPE": "FLOAT32", "DIM": VECTOR_DIM, "DISTANCE_METRIC": "COSINE"}
        )
    )

    definition = IndexDefinition(prefix=["doc:"], index_type=IndexType.HASH)
    redis_client.ft(INDEX_NAME).create_index(schema, definition=definition)
    print(f"🛠️ RediSearch index '{INDEX_NAME}' created successfully.")

# --- Store chunks ---
def store_in_redis_fast(key_prefix, text):
    chunks = chunk_text(text)
    print(f"🧩 Splitting into {len(chunks)} chunks for {key_prefix}")

    if not chunks:
        return

    embeddings = model.encode(chunks, convert_to_numpy=True)
    pipe = redis_client.pipeline()

    for idx, (chunk, emb) in enumerate(zip(chunks, embeddings)):
        norm = np.linalg.norm(emb)
        if norm > 0:
            emb = emb / norm
        vector_bytes = emb.astype(np.float32).tobytes()
        redis_key = f"doc:{key_prefix}:{idx}"
        pipe.hset(redis_key, mapping={TEXT_FIELD_NAME: chunk, VECTOR_FIELD_NAME: vector_bytes})
        pipe.expire(redis_key, EXPIRY_SECONDS)

    pipe.execute()
    print(f"✅ Stored/updated {len(chunks)} chunks for {key_prefix}")

# --- Load and store documents ---
def load_and_store_documents():
    base_dir = "/srv/askme/files"

    if not index_exists(INDEX_NAME):
        print(f"⚡ Index '{INDEX_NAME}' not found. Creating it...")
        create_redis_index()
    else:
        print(f"✅ Index '{INDEX_NAME}' already exists.")

    # External docs
    external_files = (
        glob.glob(os.path.join(base_dir, "external", "*.docx")) +
        glob.glob(os.path.join(base_dir, "external", "*.pdf")) +
        glob.glob(os.path.join(base_dir, "external", "*.xlsx")) +
        glob.glob(os.path.join(base_dir, "external", "*.txt"))
    )

    for path in external_files:
        content = read_file(path)
        if content:
            filename = os.path.basename(path)
            store_in_redis_fast(f"external:{filename}", content)

    # Internal docs by department
    internal_folders = glob.glob(os.path.join(base_dir, "internal", "*"))
    for folder in internal_folders:
        if os.path.isdir(folder):
            dept_name = os.path.basename(folder).lower()

            files = (
                glob.glob(os.path.join(folder, "*.docx")) +
                glob.glob(os.path.join(folder, "*.pdf")) +
                glob.glob(os.path.join(folder, "*.txt"))
            )

            for path in files:
                content = read_file(path)
                if content:
                    filename = os.path.basename(path)
                    store_in_redis_fast(f"internal:{dept_name}:{filename}", content)

    print("🔥 Redis vector document sync completed successfully!")

if __name__ == "__main__":
    load_and_store_documents()
