"""Knowledge of an agent: the text files of a folder, cut in chunks and searched with BM25. Standard library only,
no embeddings, so the same question always finds the same chunks.

    from rag import Knowledge
    kb = Knowledge("D:/.../knowledge/fred")
    kb.search("diameter thinner while the twin holds", k=4) -> [{"source", "chunk", "score", "text"}]

Files: .md, .txt, .json, .csv under the folder (subfolders too). Chunks follow blank lines, about CHUNK_CHARS each.
"""
import math
import os
import re

EXTENSIONS = (".md", ".txt", ".json", ".csv")
CHUNK_CHARS = 900
MAX_FILE_BYTES = 2_000_000
WORD = re.compile(r"[a-z0-9_]+")
K1, B = 1.5, 0.75


def words(text):
    return WORD.findall(text.lower())


def chunks(text):
    """Paragraphs joined up to CHUNK_CHARS; a longer paragraph is cut."""
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        while len(para) > CHUNK_CHARS:
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:CHUNK_CHARS])
            para = para[CHUNK_CHARS:]
        if cur and len(cur) + len(para) + 2 > CHUNK_CHARS:
            out.append(cur)
            cur = ""
        cur = (cur + "\n\n" + para).strip() if para else cur
    if cur:
        out.append(cur)
    return out


class Knowledge:
    """The chunks of a folder and their BM25 index."""

    def __init__(self, folder):
        self.folder = folder
        self.docs = []          # (source, n, text, words)
        if os.path.isdir(folder):
            for base, _, names in os.walk(folder):
                for name in sorted(names):
                    path = os.path.join(base, name)
                    if name.startswith("_") or not name.lower().endswith(EXTENSIONS) or os.path.getsize(path) > MAX_FILE_BYTES:
                        continue
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                    rel = os.path.relpath(path, folder).replace("\\", "/")
                    for n, chunk in enumerate(chunks(text)):
                        self.docs.append((rel, n, chunk, words(chunk)))
        self.avg = sum(len(d[3]) for d in self.docs) / len(self.docs) if self.docs else 0.0
        self.df = {}
        for d in self.docs:
            for w in set(d[3]):
                self.df[w] = self.df.get(w, 0) + 1

    def files(self):
        return sorted({d[0] for d in self.docs})

    def search(self, query, k=4):
        terms = [w for w in set(words(query)) if w in self.df]
        n = len(self.docs)
        scored = []
        for source, i, text, ws in self.docs:
            if not ws:
                continue
            counts = {}
            for w in ws:
                counts[w] = counts.get(w, 0) + 1
            score = 0.0
            for w in terms:
                tf = counts.get(w, 0)
                if tf:
                    idf = math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))
                    score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * len(ws) / self.avg))
            if score > 0:
                scored.append((score, source, i, text))
        scored.sort(key=lambda s: (-s[0], s[1], s[2]))
        return [{"source": s, "chunk": i, "score": round(sc, 3), "text": t} for sc, s, i, t in scored[:k]]
