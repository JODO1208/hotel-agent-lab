# Learning Log

Wichtige KI-Konzepte, Architekturentscheidungen und Erkenntnisse aus der Entwicklung von Hotel Agent Lab.
Neueste Einträge oben.

---

## 2026-11-30 – MVP 1: Backend-Gerüst und Hotel-Simulation

**Was gebaut wurde**
- FastAPI-Backend (Python 3.12) mit Konfiguration über `.env` (pydantic-settings).
- SQLite-Datenbank für das fiktive Hotel *Maison Lumen*: Zimmer, Gäste, Buchungen, Speisekarte, Tagesgerichte, Serviceanfragen, Concierge.
- Repository-Schicht mit Pydantic-Modellen, lesende REST-API, Health-Check mit Ollama-Prüfung, 22 pytest-Tests.

**Entscheidungen**
- **`sqlite3` + `schema.sql` statt ORM**: Das Datenmodell steht vollständig in einer lesbaren Datei. Weniger Magie, weniger Abhängigkeiten. Ein ORM (SQLAlchemy/SQLModel) würde sich erst bei Migrationen oder vielen Schreiboperationen lohnen.
- **Geschäftslogik im Code, nicht im Prompt**: „Ist ein Zimmer frei?“ beantwortet `check_availability()` deterministisch. Das LLM soll später nur entscheiden, *dass* es diese Funktion braucht, und das Ergebnis formulieren. So können Preise und Verfügbarkeiten nicht halluziniert werden.
- **Pydantic-Modelle als Tool-Vertrag**: Was ein Tool zurückgibt, ist genau das, was das LLM „sieht“. Saubere Modelle = saubere Tool-Ausgaben.
- **Strukturierte Daten vs. Wissensdokumente**: Gebühren und Uhrzeiten (maschinenlesbar) liegen in der Tabelle `policies`. Ausformulierte Regeln (Hausordnung, FAQ) kommen in Version 2 als Dokumente in die RAG-Wissensbasis. Beide Wege werden wir später vergleichen.
- **Demo-Daten relativ zu „heute“**: Buchungen werden um das aktuelle Datum herum erzeugt. Damit funktionieren Szenarien wie „Ich reise heute ab, kann ich später auschecken?“ an jedem Tag. Tests nutzen ein festes Datum, damit sie deterministisch bleiben.
- **Lokale Modelle**: `qwen3:8B` als Chat-Modell (unterstützt Tool Calling) und `qwen3-embedding:0.6b` für Embeddings – beide waren schon installiert.

**Erkenntnisse**
- Überlappung von Aufenthalten: `a.check_in < b.check_out AND a.check_out > b.check_in`. Abreise und Anreise am selben Tag kollidieren nicht – ein Test sichert genau das ab.
- Starlette empfiehlt für den TestClient inzwischen `httpx2` statt `httpx` (nur eine Deprecation-Warnung). Wir beobachten das, bevor wir wechseln.

---

## 2026-11-30 – Phase 0: Repository-Setup

**Was passiert ist**
- Öffentliches Repository `hotel-agent-lab` angelegt, Grundstruktur `backend/`, `frontend/`, `data/`, `docs/`.
- MIT-Lizenz, `.gitignore` für Python, Node, `.env`, SQLite und Vector-Store-Daten.

**Entscheidungen**
- **Monorepo** (Backend + Frontend in einem Repo): Für ein Lernprojekt einfacher zu überblicken; API-Änderungen und UI-Änderungen landen im selben Commit.
- **Lokale Daten werden nie committet**: SQLite-Dateien und Chroma-Indizes sind *generierte* Artefakte. Sie werden aus Seed-Skripten bzw. Dokumenten in `data/knowledge_base/` reproduzierbar erzeugt. So bleibt das Repo klein und frei von versehentlichen Daten.
- **Commit-Identität**: GitHub-noreply-Adresse statt lokaler Hostname-Adresse, damit keine privaten Maildaten in der öffentlichen Git-Historie stehen.

**Offene Punkte für das MVP** (erledigt in MVP 1)
- Python-Version: System-Python ist 3.9 – aktuelle FastAPI/LangChain-Versionen brauchen ≥ 3.11 → Homebrew-Python 3.12.
- Versionen geprüft (Stand 2026-11-30): FastAPI 0.165, Pydantic 2.14, LangChain 1.5, langchain-core 1.8, LangGraph 1.2, langchain-ollama 1.2.
