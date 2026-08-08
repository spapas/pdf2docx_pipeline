# pdf2docx_pipeline

Μετατρέπει σκαναρισμένα PDF σε επεξεργάσιμα .docx με πιστό layout,
χρησιμοποιώντας το Claude API μόνο εκεί που πραγματικά χρειάζεται
(κατανόηση layout από εικόνα), και τοπικό κώδικα για όλα τα υπόλοιπα.

## Setup

```bash
pip install -r requirements.txt
# χρειάζεται επίσης: tesseract-ocr (με ελληνικό language pack) + libreoffice
sudo apt install tesseract-ocr tesseract-ocr-ell libreoffice

export ANTHROPIC_API_KEY=sk-ant-...
```

**Προσοχή στο `tesseract-ocr-ell`**: αν λείπει, το tesseract ΔΕΝ κάνει crash —
απλά υποβαθμίζει αθόρυβα σε αναγνώριση με λατινικό αλφάβητο πάνω σε ελληνικό
κείμενο και βγαίνει με exit code 0 (το ανακάλυψα δοκιμάζοντας το ίδιο το
pipeline). Το `ocr_draft.py` ελέγχει ρητά τα εγκατεστημένα language packs
πριν καλέσει το tesseract, ακριβώς γι' αυτό τον λόγο.

## Χρήση

```bash
python pipeline.py input.pdf --out output.docx --lang deu
```

`--lang` είναι ο κωδικός γλώσσας του tesseract (π.χ. `ell` ελληνικά, `deu`
γερμανικά, `ell+eng` μεικτό). **Το ορίζεις εσύ ρητά** — δεν προσπαθούμε να
το μαντέψουμε αυτόματα. Δοκίμασα το tesseract OSD (αυτόματος εντοπισμός
script) σαν εναλλακτική και απέτυχε σε πραγματικά PDF (μπερδεύτηκε μεταξύ
ελληνικών/κυριλλικών με confidence 3/100) — δεν αξίζει την πολυπλοκότητα
όταν η γλώσσα πηγής είναι κάτι που ήδη ξέρεις πριν ξεκινήσεις.

Προαιρετικά flags:
- `--dpi 150` ανάλυση εξαγωγής εικόνων (default 150, αρκετό για τυπωμένο κείμενο)
- `--template-map "2:1,3:1,4:1"` λέει στο pipeline ότι οι σελίδες 2,3,4
  είναι το ΙΔΙΟ template με τη σελίδα 1 (βλ. "Μείωση κόστους" παρακάτω) —
  έτσι δεν καλεί το API ξανά γι' αυτές, μόνο διαβάζει τα μεταβλητά πεδία τοπικά.
- `--max-fix-attempts 2` πόσες φορές θα ξαναδοκιμάσει το API να διορθώσει
  μια σελίδα που δεν ταιριάζει οπτικά με το πρωτότυπο.

## Αρχιτεκτονική (ποιο βήμα τρέχει πού)

| Βήμα | Πού τρέχει | Αρχείο |
|---|---|---|
| PDF → εικόνες σελίδων | Τοπικά (PyMuPDF) | `extract_images.py` |
| Draft OCR κειμένου | Τοπικά (tesseract) | `ocr_draft.py` |
| Κατανόηση layout εικόνας → structured JSON | **API (εναλλάξιμο provider)** | `providers/` |
| JSON → .docx | Τοπικά (python-docx) | `docx_builder.py` |
| Render docx→PDF→εικόνες + σύγκριση με πρωτότυπο | Τοπικά (LibreOffice + PIL) | `verify.py` |
| Διόρθωση σελίδας που δεν ταιριάζει | **API** (μόνο αν χρειαστεί) | `providers/*::fix_page_blocks` |

Το μόνο κομμάτι που πληρώνεις tokens είναι το `providers/`. Όλα τα
υπόλοιπα (εξαγωγή εικόνων, OCR draft, χτίσιμο docx, rendering, σύγκριση
εικόνων) είναι ντετερμινιστικός κώδικας.

## Το ενδιάμεσο σχήμα (schema)

Ο provider δεν επιστρέφει docx απευθείας — επιστρέφει μια λίστα από
"blocks" (heading / paragraph / table / spacer) σε JSON, μέσω forced
tool/function calling με αυστηρό schema (βλ. `schema.py`). Αυτό το
ενδιάμεσο JSON είναι αυτό που μετατρέπεται ντετερμινιστικά σε πραγματικό
.docx από το `docx_builder.py` — ίδιο ανεξάρτητα από ποιος provider το
παρήγαγε. Το πλεονέκτημα: το ίδιο schema μπορεί να γίνει docx, pdf, ή
html χωρίς να ξαναρωτήσεις το μοντέλο, και η αλλαγή provider δεν σπάει
τίποτα downstream.

## Providers — ποιο API κάνει την εξαγωγή layout από εικόνα

Το `--provider` επιλέγει ποιο API κάνει το ΜΟΝΟ κομμάτι του pipeline που
κοστίζει tokens: το vision call που διαβάζει μια σελίδα και επιστρέφει
δομημένο JSON (`providers/`). Όλα υλοποιούν το ίδιο interface
(`providers/base.py::VisionProvider`) και επιστρέφουν το ίδιο `Page`/`Block`
σχήμα — γι' αυτό η εναλλαγή provider δεν αγγίζει καθόλου το
`docx_builder.py` ή το `verify.py`.

### Anthropic (Claude) — default

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python pipeline.py input.pdf --provider anthropic
```
Forced tool use (`tool_choice: {"type":"tool", ...}`) + `strict: true`
(grammar-constrained sampling — πραγματική εγγύηση σχήματος, όχι μόνο
εκπαιδευμένη συμπεριφορά). Model default: `claude-sonnet-5` (env var
`ANTHROPIC_MODEL` για override· έλεγξε τρέχοντα μοντέλα στο docs.claude.com).

### OpenAI

```bash
export OPENAI_API_KEY=sk-...
python pipeline.py input.pdf --provider openai --model gpt-4o
```
Function calling με `tool_choice` σε συγκεκριμένη function.
**Χωρίς `strict: true`** εξ ορισμού — το OpenAI Structured Outputs
απαιτεί συγκεκριμένη μορφή schema (`additionalProperties: false` παντού,
όλα τα πεδία `required`) που το δικό μας `schema.py` δεν ικανοποιεί ακόμα.
Δουλεύει σωστά (best-effort σχήμα), απλά χωρίς τη σκληρή εγγύηση.
Model default: `gpt-4o` (env var `OPENAI_MODEL`).

### Google Gemini

```bash
export GEMINI_API_KEY=...
python pipeline.py input.pdf --provider gemini --model gemini-2.5-flash
```
Function calling με `function_calling_config.mode="ANY"` +
`allowed_function_names`. Χρησιμοποιεί το νεότερο `google-genai` SDK
(`parameters_json_schema` — δέχεται απευθείας το δικό μας JSON Schema,
χωρίς να χρειάζεται μετατροπή σε OpenAPI-style). Model default:
`gemini-2.5-flash` (env var `GEMINI_MODEL`).

### DeepSeek

```bash
export DEEPSEEK_API_KEY=...
python pipeline.py input.pdf --provider deepseek
```
OpenAI-compatible API (ίδιο SDK, διαφορετικό `base_url`). **Σημαντική
επιφύλαξη**: η υποστήριξη εικόνας στο hosted DeepSeek API είναι
αβέβαιη/πρόσφατη τη στιγμή που γράφτηκε αυτό — οι πηγές διαφωνούν αν
είναι ήδη διαθέσιμη γενικά ή ακόμα σε δοκιμαστική φάση. **Έλεγξε το
επίσημο https://api-docs.deepseek.com πριν βασιστείς σε αυτό.** Αν το
API σου απορρίψει την εικόνα, δύο εναλλακτικές: (α) πέρασε το DeepSeek
μέσω OpenRouter, (β) χρησιμοποίησέ το μόνο για κειμενικά βήματα, όχι για
την εξαγωγή layout.

### OpenRouter

```bash
export OPENROUTER_API_KEY=sk-or-...
python pipeline.py input.pdf --provider openrouter --model "anthropic/claude-sonnet-5"
```
Ένα ενιαίο OpenAI-compatible endpoint που δρομολογεί σε δεκάδες
providers/μοντέλα με ένα key. **Το μοντέλο που θα διαλέξεις πρέπει να
υποστηρίζει ΚΑΙ εικόνα ΚΑΙ forced tool calling** — αυτό εξαρτάται από
το underlying μοντέλο, όχι από το OpenRouter καθαυτό. Δες
openrouter.ai/models και φίλτραρε για "tools" + "vision" πριν διαλέξεις
`--model`.

### OpenCode (Go) — γιατί ΔΕΝ είναι έκτος provider εδώ

Ζήτησες να προσθέσω και "opencode go", αλλά, αφού το έλεγξα, το
**OpenCode δεν είναι hosted model API** — είναι ένα open-source,
terminal-based AI coding agent (γραμμένο σε Go), αντίστοιχο του Claude
Code, που ο ίδιος συνδέεται σε 75+ providers (Anthropic, OpenAI, Gemini,
Groq, AWS Bedrock, OpenRouter, ακόμα και τοπικά μοντέλα) μέσω δικού του
auth/config συστήματος (`opencode auth login`). Δεν έχει δικό του
"μοντέλο" να καλέσεις με ένα `messages.create()` — αυτό που θα καλούσες
θα ήταν ούτως ή άλλως ένας από τους παραπάνω 5 providers, μέσω του
OpenCode σαν ενδιάμεσο.

Αν πραγματικά θες να δουλέψεις μέσω OpenCode (π.χ. επειδή θες τη δική
του agentic διαχείριση session/permissions), εκθέτει ένα τοπικό HTTP
server με OpenAPI + JS/TS SDK (`@opencode-ai/sdk`) που μπορείς να
προγραμματίσεις — αλλά αυτό είναι εντελώς διαφορετικό μοντέλο
ενσωμάτωσης (στέλνεις "μηνύματα" σε agent session με πρόσβαση σε
shell/αρχεία, όχι απλό "εικόνα μέσα, JSON έξω" API call), και δεν
ταιριάζει στο pattern του δικού μας `VisionProvider` interface. Δεν το
πρόσθεσα σαν ψεύτικο "provider" επειδή θα ήταν λάθος αφαίρεση — πες μου
αν τελικά το θες, είναι ξεχωριστό κομμάτι δουλειάς.

## Μείωση κόστους σε πολυσέλιδα έγγραφα με επαναλαμβανόμενα templates

Αν το PDF σου έχει π.χ. 10 σελίδες που είναι το ίδιο έντυπο με διαφορετικά
νούμερα (όπως τα ενημερωτικά σημειώματα του e-ΕΦΚΑ που έφτιαξα παραπάνω),
δεν χρειάζεται vision call για κάθε σελίδα:

1. Καλείς το API μία φορά για μία αντιπροσωπευτική σελίδα → παίρνεις το
   "block schema" με placeholders όπου είναι τα νούμερα.
2. Για τις υπόλοιπες πανομοιότυπες σελίδες, τρέχεις τοπικά μόνο OCR/regex
   στα συγκεκριμένα κελιά με τα νούμερα και τα περνάς μέσα στο ίδιο
   template — μηδέν επιπλέον vision tokens.

Αυτό κάνει το `--template-map` flag.
