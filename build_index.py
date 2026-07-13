from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_chroma import Chroma


KNOWLEDGE_DIR = Path("knowledge")
VECTOR_DB_DIR = "vector_db"

def load_markdown_documents(directory: Path):
    documents = []

    for file_path in directory.rglob("*.md"):
        try:
            content = file_path.read_text(encoding="utf-8")

            # 跳过空文件
            if not content.strip():
                continue

            document = Document(
                page_content=content,
                metadata={
                    "source": str(file_path),
                    "filename": file_path.name,
                },
            )

            documents.append(document)

        except UnicodeDecodeError:
            print(f"无法读取文件（编码错误）: {file_path}")

    return documents

# 加载 Markdown
documents = load_markdown_documents(KNOWLEDGE_DIR)

print(f"读取文档数量: {len(documents)}")

if not documents:
    raise RuntimeError("knowledge 目录中没有找到 Markdown 文件")

# 切分文本
splitter = RecursiveCharacterTextSplitter(
    chunk_size=800,
    chunk_overlap=150,
)

chunks = splitter.split_documents(documents)

print(f"生成文本块: {len(chunks)}")

# 创建 Embedding 模型
embeddings = HuggingFaceEmbeddings(
    model_name="BAAI/bge-small-zh-v1.5"
)

# 创建 Chroma 向量数据库
import shutil

if Path(VECTOR_DB_DIR).exists():
    shutil.rmtree(VECTOR_DB_DIR)

db = Chroma.from_documents(
    documents=chunks,
    embedding=embeddings,
    persist_directory=VECTOR_DB_DIR,
)

print("知识库创建完成")