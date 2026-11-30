# Learning Log

Wichtige KI-Konzepte, Architekturentscheidungen und Erkenntnisse aus der Entwicklung von Hotel Agent Lab.
Neueste Einträge oben.

---

## 2026-11-30 – Phase 0: Repository-Setup

**Was passiert ist**
- Öffentliches Repository `hotel-agent-lab` angelegt, Grundstruktur `backend/`, `frontend/`, `data/`, `docs/`.
- MIT-Lizenz, `.gitignore` für Python, Node, `.env`, SQLite und Vector-Store-Daten.

**Entscheidungen**
- **Monorepo** (Backend + Frontend in einem Repo): Für ein Lernprojekt einfacher zu überblicken; API-Änderungen und UI-Änderungen landen im selben Commit.
- **Lokale Daten werden nie committet**: SQLite-Dateien und Chroma-Indizes sind *generierte* Artefakte. Sie werden aus Seed-Skripten bzw. Dokumenten in `data/knowledge_base/` reproduzierbar erzeugt. So bleibt das Repo klein und frei von versehentlichen Daten.
- **Commit-Identität**: GitHub-noreply-Adresse statt lokaler Hostname-Adresse, damit keine privaten Maildaten in der öffentlichen Git-Historie stehen.

**Offene Punkte für das MVP**
- Python-Version: System-Python ist 3.9 – für aktuelle LangChain/LangGraph-Versionen wird Python ≥ 3.10 benötigt (Homebrew-Python 3.12 ist vorhanden).
- Aktuelle stabile Versionen von LangChain, LangGraph, FastAPI, Vite, React Flow vor dem Start prüfen.
