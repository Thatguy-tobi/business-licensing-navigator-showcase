"""Where everything lives. Every folder and file path in the project comes from here.

Settings such as model ids and keys stay in .env (ENV_FILE); the code that uses each one reads it
when it is needed, so tests can change them. See README.md for what each folder is for.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

# what the agent knows (built by build_knowledge/)
KNOWLEDGE = ROOT / "knowledge"
SOURCES_FILE = KNOWLEDGE / "sources" / "sources.json"
OFFICIAL_PAGES = KNOWLEDGE / "official_pages"     # <id>.txt, manifest.json, raw/, manual/
DOCUMENT_MARKDOWN = OFFICIAL_PAGES / "markdown"   # <id>.md: each raw document as Markdown (step 8)
OCR_CACHE = OFFICIAL_PAGES / "ocr"                # <id>.json: OCR of scanned pages, by PDF sha256 (step 8)
SUMMARIES = KNOWLEDGE / "summaries"
FORMS = KNOWLEDGE / "forms"                       # <filing>.yaml: the fields an official form asks for
FONTS = ROOT / "src" / "assets" / "fonts"         # Noto Sans (SIL OFL), for names written on official forms
GRAPH_DIR = KNOWLEDGE / "graph"                   # sketch.yaml (answer key), graph.json (loaded)
CHUNKS_FILE = KNOWLEDGE / "search_index" / "chunks.json"
DOCUMENT_CHUNKS_FILE = KNOWLEDGE / "search_index" / "document_chunks.json"   # step 9; confidential sources left out

# what the experiments found (written by experiments/ and build_knowledge/step4)
RESULTS = ROOT / "results"
TEST_QUESTIONS = RESULTS / "test_questions"
REPORTS = RESULTS / "reports"
GRAPH_SCORES = RESULTS / "graph_scores"           # comparison_<model>.md, extracted/

# made while the app runs (git-ignored)
LOCAL_DATA = ROOT / "local_data"
SESSIONS_DIR = LOCAL_DATA / "sessions"
LOGS_DIR = LOCAL_DATA / "logs"
APP_DB = LOCAL_DATA / "app" / "navigator.db"
CONFIDENTIAL_CHUNKS_FILE = LOCAL_DATA / "search_index" / "document_chunks_confidential.json"   # S6, S7 (step 9)
