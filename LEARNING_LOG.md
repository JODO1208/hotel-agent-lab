# Learning Log

Wichtige KI-Konzepte, Architekturentscheidungen und Erkenntnisse aus der Entwicklung von Hotel Agent Lab.
Neueste Einträge oben.

---

## 2026-12-01 – Version 3: Human-in-the-Loop, Gedächtnis, Live-Graph, Learning Mode

### Human-in-the-Loop mit `interrupt()`
- **Bestätigungspflichtige Aktionen:** Room-Service-Bestellung, Late Check-out buchen, Aufenthalt verlängern, Präferenz speichern. Jedes dieser Tools rechnet zuerst ein Angebot aus und ruft dann `interrupt(payload)` auf. LangGraph hält den Graphen an und speichert den Zustand. Der Gast sieht einen Dialog, und erst `Command(resume=…)` über `/api/chat/confirm` setzt den Graphen fort.
- **Das Modell kann nichts selbst bestätigen.** Die Entscheidung liegt außerhalb des LLM.
- **Wichtiges Detail:** Beim Fortsetzen läuft das Tool **von vorn**. Vor `interrupt()` wird deshalb nur gelesen und gerechnet, geschrieben wird erst danach. Nach der Bestätigung wird der Zustand noch einmal geprüft, denn er könnte sich inzwischen geändert haben.
- **Live gesehen, warum das wichtig ist:** qwen3 hat bei einer Bestellung den Sonderwunsch „Please bring at 19:30“ **erfunden**. Er stammte wörtlich aus dem Beispiel in meiner Tool-Beschreibung. Der Bestätigungsdialog hat es sichtbar gemacht, bevor etwas passierte. Lehre: **Beispiele in Tool-Beschreibungen können als Werte durchsickern.** Die Beschreibung lautet jetzt „ONLY wishes the guest explicitly stated – never invent“.
- **Sicherheitsfehler durch einen Test gefunden:** Ruft das Modell zwei bestätigungspflichtige Tools **parallel** auf, laufen beide in Threads innerhalb eines Knotens. Beim Fortsetzen werden die Entscheidungen den `interrupt()`-Aufrufen nach Reihenfolge zugeordnet, und diese ist bei Threads nicht garantiert. Folge: Meine Ablehnung landete bei der falschen Aktion, beides wurde gespeichert. Lösung im Tool-Guard: **nur eine bestätigungspflichtige Aktion pro Schritt**, weitere werden blockiert und später nacheinander gestellt. Dazu wird jede Entscheidung per Interrupt-ID adressiert.
- **Weitere Absicherung:** Während eine Entscheidung aussteht, lehnt `/api/chat` neue Nachrichten ab (409). Eine Session ist an ein Zimmer gebunden. Jede Buchungsänderung landet in einem Prüfprotokoll (`booking_changes`).

### Gedächtnis: Kurzzeit vs. Langzeit vs. RAG
- **Kurzzeitgedächtnis:** der State im LangGraph-Checkpointer pro Session, also Nachrichten, Intent und Zähler. Er ist im AI Lab unter „State & Gedächtnis“ sichtbar, und „Neues Gespräch“ löscht ihn.
- **Langzeitgedächtnis:** Präferenzen pro Gast in SQLite. Sie werden nur **mit Einwilligung** gespeichert (wieder per `interrupt()`), nur aus einer festen Liste von Kategorien und mit einem Filter gegen Kontakt-, Zahlungs- und Ausweisdaten. Der Gast kann alles sehen und jederzeit löschen. Gespeicherte Präferenzen fließen in jeden Agent-Prompt ein. Allergien sind Gesundheitsdaten (DSGVO Art. 9), daher ist die Einwilligung hier Pflicht und keine Kür.
- **Unterschied zu RAG:** RAG liefert allgemeines Wissen für alle Gäste aus Dokumenten, das Gedächtnis persönliche Fakten über einen Gast. Beides landet im Kontext des Modells, aber mit unterschiedlichen Regeln.
- **Eigene Tabelle statt LangGraph-`Store`:** Sie liegt neben den Gastdaten, braucht keine zusätzlichen Pakete, und Kategorien und Einwilligung lassen sich in SQL erzwingen.

### Live-Workflow-Graph (React Flow)
- Der Graph zeigt ausgeführte (×n), übersprungene (gestrichelt), aktive (pulsierend) und pausierte (⏸) Knoten. Durchlaufene Kanten werden hervorgehoben und mit Anzahl beschriftet.
- „Live“ heißt hier: Der Trace wird während des Laufs fortgeschrieben, und das Lab fragt ihn alle 0,6 s ab, solange ein Lauf aktiv ist. WebSockets wären möglich, waren aber für diesen Zweck nicht nötig.
- Das AI Lab wird erst beim Öffnen geladen (Code-Splitting). Das Gäste-Bundle bleibt dadurch rund 280 kB kleiner.

### Learning Mode
- Ein Schalter im Header blendet „?“-Buttons an Intent, Tool-Chips, Quellen, Bestätigungen, Gedächtnis und jedem Trace-Schritt ein.
- Die Erklärungen werden **deterministisch** aus den echten Trace-Daten und festen Konzepttexten erzeugt, nicht von einem LLM. Sie beschreiben, was tatsächlich passiert ist (Was, Warum, Eingabe, Ausgabe, Alternative), und erfinden keine „Begründungen“.

### UX-Fehler nebenbei behoben
- Beim Wechsel von der Rezeption ins AI Lab wurde die Gastansicht ausgehängt, und **Chat und laufender Stream gingen verloren**; das bestand seit MVP 3. Jetzt bleiben beide Bereiche geladen, der inaktive wird nur versteckt.

---

## 2026-12-01 – Version 2: LangGraph-Workflow und RAG

### RAG – Wissensdatenbank
- 10 fiktive Hotel-Dokumente (Markdown). Sie enthalten auch Wissen, das nicht in der Datenbank steht: Hausordnung, Fundsachen, Barrierefreiheit, E-Auto-Laden.
- **FAISS statt Chroma:** Chroma hätte 31 Abhängigkeiten mitgebracht (u. a. Kubernetes-Client, gRPC, ONNX-Runtime, OpenTelemetry), FAISS nur 2. Für ein öffentliches Repo ist eine kleinere Angriffsfläche ein echtes Argument. Der eigene Store (FAISS-Index + JSON mit den Chunks, ca. 100 Zeilen) zeigt außerdem, was ein Vector Store eigentlich ist.
- **Chunking:** erst nach `##`-Überschriften, dann nach Länge (≤ 700 Zeichen, 100 Überlappung). Jeder Chunk bekommt „Titel › Abschnitt“ vorangestellt (*contextual header*), sonst weiß „25 EUR pro Nacht“ nicht, dass es um Hunde geht. Ergebnis: 52 Chunks.
- **Asymmetrische Embeddings:** Qwen3-Embedding erwartet bei *Fragen* ein Instruktions-Präfix, bei *Dokumenten* keins. Gemessen:

  | Frage | ohne Präfix | mit Präfix |
  |---|---|---|
  | Darf ich meinen Hund mitbringen? | 0,52 | 0,69 |
  | Wo kann ich mein E-Auto laden? | 0,41 | 0,63 |
  | Can I smoke on the balcony? (EN → DE-Dokument) | 0,44 | 0,60 |
  | Was kostet ein Flug nach Paris? (themenfremd) | 0,29 | 0,41 |

  Das Präfix hebt **alle** Scores. Deshalb muss der Schwellwert pro Setup kalibriert werden; 0,35 hätte die Paris-Frage durchgelassen. Gewählt: **0,45**.
- **Sprachübergreifend:** Englische Fragen finden deutsche Dokumente, weil das Embedding-Modell mehrsprachig ist.
- **Ein Fakt, zwei Orte:** Gebühren und Uhrzeiten stehen in SQLite (für Tools) und im Fließtext (für RAG). Ein Konsistenztest vergleicht beide, sonst würden die Antworten je nach Quelle widersprüchlich.
- **Veralteter Index** ist ein klassischer, stiller RAG-Fehler. Ein Manifest mit Dokument-Hashes, Modell und Chunk-Einstellungen erzwingt einen Neubau, sobald sich etwas ändert.

### LangGraph-Workflow statt generischer Schleife
- **Graph:** `safety_check → classify_intent → agent ⇄ tools → validate`, dazu `escalate` als Notfallzweig.
- **Intent zuerst:** Strukturierte Ausgabe (`with_structured_output(IntentResult)`) liefert Intent, Sprache und eine Zusammenfassung in einem Satz. Danach bekommt der Agent nur 2–4 passende Tools statt 11.
- **Erlaubnisliste im Code:** Ein Wrapper am `ToolNode` blockiert Tools, die nicht zum Intent gehören. Blockierte Aufrufe erscheinen ausdrücklich im Trace.
- **Notfälle ohne LLM:** Regex-Regeln erkennen Feuer, Rauch, Verletzungen usw. in 0 ms. Gegenbeispiele sind getestet: „Kann ich rauchen?“, „fire exit“, „fireplace“ und „Frau Brandt“ lösen nichts aus.
- **Validierungsknoten** (deterministisch): Wurde eine Faktenfrage ohne Tool beantwortet, geht es einmal zurück zum Agenten. Die verworfene Antwort wird per `RemoveMessage` aus dem Gedächtnis entfernt.
- **Fallbacks:** Scheitert der Klassifizierer, greifen Schlüsselwort-Regeln.

### Vorher/Nachher mit qwen3:8B (MVP 2 → V2)
| Frage | MVP 2 | Version 2 |
|---|---|---|
| Eine Stunde später auschecken? | kein Tool / erfundene 30 € / falsche Option (14 Uhr) | **12:00 Uhr, 20 €** ✔ |
| Hund mitbringen? | richtige Daten, widersprüchlich formuliert | korrekt, **mit Quelle** ✔ |
| Rauch im Flur | normaler LLM-Lauf | **sofortige Eskalation**, dringendes Ticket ✔ |
| Taxi zum Flughafen | – | ungültiges Argument → **Selbstkorrektur** → Angebot 45 € ✔ |
| Lärm-Beschwerde | – | Modell *versprach* ein Ticket, legte keins an → **Workflow legt es an** ✔ |

### Bugs, die erst der Live-Test gezeigt hat
1. **Ungültige Tool-Argumente brachten den Lauf zum Absturz:** `create_agent` fängt `ToolInvocationError` automatisch ab, mein eigener `ToolNode`-Fehler-Handler kannte ihn nicht. Lehre: Wer eine Abstraktion ersetzt, muss auch ihre stillen Garantien ersetzen.
2. **„Versprochen, aber nicht getan“:** Kleine Modelle formulieren gern „Wir erstellen sofort eine Anfrage“, ohne das Tool aufzurufen. Prompts allein reichten nicht. Erst die **deterministische Garantie im Workflow** löst das zuverlässig.
3. **Früher Check-in:** Das Modell sagte „nicht möglich“, obwohl die Regel 12:00 Uhr gegen 30 € erlaubt. Gelöst wie beim späten Check-out: Die Buchungsabfrage liefert die Regel gleich mit.

### Offene Beobachtungen → Evaluation (Version 4)
- **„Is there a pool?“:** „no pool“ ist richtig, aber das Modell dichtet „small indoor swimming area“ dazu (aus „Tauchbecken“). RAG verhindert also keine Ausschmückungen beim Formulieren.
- **Retrieval-Rauschen:** Bei der Hunde-Frage lag auch „Hausordnung › Rauchen“ knapp über der Schwelle und erschien als Quelle.
- **Latenz:** 5–14 s pro Antwort lokal, die Intent-Erkennung kostet etwa 2,4 s davon. Ein Kandidat für ein kleineres Klassifizierungsmodell.

---

## 2026-11-30 – MVP 3: Frontend und Sicherheits-Grundlage

**Was gebaut wurde**
- React-19-Frontend (Vite 8, TypeScript 7, Tailwind 4) mit zwei Bereichen:
  - **Rezeption:** Hotel-Branding, Begrüßung mit Gastname, Quick Actions, gestreamte Antworten, Tool-Schritte als Chips, Panel „Ihr Aufenthalt“ und „Ihre Anfragen“ mit Live-Status, Deutsch/Englisch.
  - **AI Lab:** Liste aller Agent-Läufe und Trace-Detail mit Zeitleiste (Wasserfall), Entscheidungen („Tool aufrufen → …“ / „Antwort formulieren“), aufklappbarem Input/Output je Schritt, Tokens, Learning-Mode-Erklärung.
- Sicherheits-Grundlage für ein öffentliches Repo, siehe [SECURITY.md](SECURITY.md).

**Entscheidungen**
- **SSE über `fetch` statt `EventSource`:** `EventSource` kann nur GET; der Chat ist ein POST mit JSON-Body. Deshalb liest ein eigener kleiner Parser den Antwort-Stream (`src/lib/sse.ts`, getestet inklusive Events, die über mehrere Netzwerk-Chunks verteilt ankommen).
- **Vite-Proxy `/api`:** Das Frontend kennt nur relative URLs. Es enthält keine Keys und spricht nie direkt mit einem Modell. In Produktion liegt beides hinter derselben Domain.
- **Wenige Abhängigkeiten:** kein UI-Framework, nur `react-markdown` + `remark-gfm` (Markdown-Antworten) und `lucide-react` (Icons). `react-markdown` rendert kein rohes HTML, deshalb kann eine Modellantwort kein Skript einschleusen (XSS).
- **System-Schriften statt Google Fonts:** keine Anfrage an Dritte und damit kein Tracking (DSGVO).
- **Zwischentext verwerfen:** Text, den das Modell vor einem Tool-Aufruf streamt, ist ein Zwischenschritt und wird beim nächsten Modellaufruf ersetzt.

**Sicherheit (öffentliches Repo)**
- Git-Historie geprüft: keine Secrets, nur die noreply-Adresse. GitHub Secret Scanning und Push Protection sind aktiv.
- CI: gitleaks über die gesamte Historie, Backend-Tests, Frontend-Lint, Tests, Build und `npm audit`. Dazu Dependabot für pip, npm und Actions, minimale Rechte für die Workflows.
- Backend: Security-Header, CORS-Allow-List ohne Credentials, Validierung (Länge der Nachricht, Format von Zimmer- und Session-IDs), API-Keys als `SecretStr`.
- `APP_ENV=production` schaltet `/docs` und alle Lab-Endpunkte ab (Traces, Buchungslisten, Demo-Gäste). **Die App hat noch keine Anmeldung.** Das ist in SECURITY.md als bekannte Grenze dokumentiert.
- npm 11 führt Install-Skripte nur noch nach Freigabe aus (`fsevents` bleibt blockiert, es ist optional). Das ist ein Schutz gegen Supply-Chain-Angriffe.

---

## 2026-11-30 – MVP 2: Der erste Agent

**Was gebaut wurde**
- Agent mit `create_agent` (LangChain 1.5, intern ein LangGraph-Graph) und 10 Hotel-Tools.
- `POST /api/chat` mit Streaming (Server-Sent Events), Gesprächsgedächtnis pro Session, Execution Traces unter `/api/traces`.
- Terminal-Chat `python -m app.cli`, 42 Tests (davon 7 Agent-Tests mit einem Fake-Modell nach Skript).

**Konzepte**
- **Tool Calling:** Das Modell bekommt pro Tool Name, Beschreibung und JSON-Schema. Statt Text antwortet es mit `{"name": ..., "args": ...}`. LangChain führt die Funktion aus und gibt das Ergebnis als `ToolMessage` zurück. Dann entscheidet das Modell erneut: weiteres Tool oder fertige Antwort. Diese Schleife ist der **Agent**.
- **Docstrings sind Prompts:** Die Tool-Beschreibung ist der Text, mit dem das Modell entscheidet. Eine präzisere Beschreibung der Prioritäten („Klimaanlage = high, nicht urgent“) hat das Verhalten sofort korrigiert.
- **Middleware:** Hängt sich in die Agent-Schleife ein. Wir nutzen sie für den dynamischen System-Prompt (Datum, Gastname), Limits für Modell- und Tool-Aufrufe (= maximale Iterationen) und die Behandlung von Tool-Fehlern.
- **Kontext statt Argument:** Die Zimmernummer kommt aus dem `GuestContext` der App, nicht vom Modell. So kann ein Gast den Agenten nicht dazu bringen, fremde Buchungen zu lesen. Das ist eine Sicherheitsgrenze, die nicht vom Prompt abhängt.
- **Checkpointer = Kurzzeitgedächtnis:** LangGraph speichert den Zustand (die Nachrichten) pro `thread_id`. Eine Folgefrage („Und wie ist der Status?“) funktioniert deshalb ohne erneute Angaben. Mit `DELETE /api/chat/sessions/{id}` wird der Verlauf gelöscht.
- **Streaming-Events:** `astream_events` liefert Tokens, Tool-Starts und -Ergebnisse. Daraus entstehen gleichzeitig die Chat-Ausgabe und der Trace.
- **Tests ohne LLM:** Ein Fake-Modell liefert vorgegebene Tool-Aufrufe. Damit sind Schleife, Tools, Streaming und Traces deterministisch testbar. Die Antwortqualität des echten Modells ist eine andere Frage und gehört in die Evaluation (Version 4).

**Beobachtungen mit qwen3:8B** (lokal, ~4–8 s pro Antwort)
1. *„Kann ich eine Stunde später auschecken?“* – Im ersten Versuch hat das Modell **gar kein Tool** aufgerufen und eine Zusage erfunden. Ein schärferer Prompt („Du weißt nichts über dieses Hotel …“) führte zu Tool-Aufrufen. Die Regeln zum späten Check-out wurden trotzdem erfunden (30 € statt 20 €).
2. Ein zusätzliches Tool `check_late_checkout` wurde vom Modell ignoriert. Funktioniert hat erst, die berechneten Optionen direkt in `get_my_booking` mitzuliefern. **Lehre: Tools so schneiden, dass das Modell mit einem Aufruf alles hat, was es für die Aufgabe braucht.** Rest-Fehler: Es nennt die Option für 14:00 statt für 12:00 Uhr. Die Zahlen stimmen, aber die Auswahl passt nicht zur Frage.
3. Denkmodus (`reasoning=True`): etwa 4× langsamer, antwortete auf Englisch, nicht genauer. Bleibt aus.
4. Ungültiges Argument (`category: "dinner"`) → Fehler → das Modell hat sich im nächsten Schritt selbst korrigiert. Die Fehlerbehandlung zahlt sich aus.
5. Haustier-Frage: richtige Daten, widersprüchliche Formulierung („Leider nicht … ein Hund bis 15 kg ist erlaubt“).

→ Diese Fälle werden die ersten **Evaluations-Testfälle**. Sie begründen außerdem den kontrollierten LangGraph-Workflow (Intent → Router → Validierung) in Version 2.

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
