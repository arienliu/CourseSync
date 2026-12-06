# CourseSync

[English](README.md) | [简体中文](README.zh-CN.md) | Italiano

CourseSync tiene traccia del materiale dei tuoi corsi al PoliTo, qualunque cosa tu studi. A ogni esecuzione:

1. **raccoglie** avvisi e file nuovi o modificati dalle pagine dei tuoi corsi sul Portale della Didattica e, se vuoi, dalla cartella Google Drive di un atelier e dalle e-mail dei tuoi docenti (mai i caricamenti degli altri studenti),
2. li **legge** per intero (testo e immagini) con Claude,
3. tiene aggiornata una **wiki dei corsi** (consegne e loro requisiti, preparazione agli esami, argomenti delle lezioni, avvisi) che puoi sfogliare o a cui puoi fare domande,
4. scrive un breve **report** in inglese: `data/reports/LATEST.md`.

> **Sei nuovo? Il modo più semplice: lascia fare a Claude.** Apri Claude Code in una cartella dal percorso breve, come `D:\` (la scheda **Code** dell'app desktop di Claude, oppure `claude` in un terminale) e invia questa riga:
>
> ```text
> Set up CourseSync for me, following https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md
> ```
>
> Claude installa tutto e si ferma quando ha bisogno di te (per approvare le installazioni, accedere al PoliTo in Chrome, controllare i tuoi corsi). Puoi scrivergli anche in italiano. Vedi [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md) (in inglese).
>
> **Oppure fallo da solo** con [docs/GETTING_STARTED.it.md](docs/GETTING_STARTED.it.md) (circa 30–45 minuti, senza bisogno di saper programmare). `school-setup` trova i tuoi corsi sul portale e scrive l'elenco dei corsi, così non devi compilarlo a mano.
>
> L'ha creato uno studente per i propri corsi e lo condivide perché possano usarlo anche altri studenti. **Non è affiliato al Politecnico di Torino né approvato da esso.** Se lo usi, usa solo il tuo account, raccogli solo ciò che puoi già vedere e rispetta le regole informatiche e sul diritto d'autore del tuo ateneo. Il materiale dei corsi non fa mai parte di questo repository. Licenza: [MIT](LICENSE).

Perché: per sapere quali sono le consegne e cosa richiedono, e per prepararti agli esami finali. La descrizione in una pagina di ciò che deve fare è [docs/VISION.md](docs/VISION.md) (in inglese).

## Cosa ti serve

- **Windows 10 o 11.** Per macOS c'è il codice ma non è ancora stato provato ([guida §12](docs/GETTING_STARTED.it.md#12-su-un-mac-non-ancora-provato)); Linux non è supportato.
- **Google Chrome**, **Python** 3.12 o più recente e **Git**, tutti gratuiti.
- **Il tuo account PoliTo.**
- **Claude Code con un piano Claude a pagamento, uno per persona.** È Claude a leggere, e ogni studente usa CourseSync con il proprio piano. Senza, CourseSync scarica e conserva comunque tutto, ma nulla viene letto. Una prima lettura di un semestre intero usa gran parte dei limiti di utilizzo di un piano ([quanto costa la lettura](docs/GETTING_STARTED.it.md#8-quanto-costa-la-lettura)).

Funziona sul tuo computer. File dei corsi, wiki, report e sessioni di accesso non lo lasciano mai e non finiscono mai in Git.

## Stato (2026-12-04)

| Parte | Stato |
| --- | --- |
| Configurazione | ✅ `school-setup` trova i corsi di uno studente sul portale, di qualsiasi corso di laurea, e scrive l'elenco dei corsi. Finora provato sui corsi di Architettura dell'autore |
| Raccolta | ✅ Pagine dei corsi (file e avvisi), la cartella Drive di un atelier (cartelle di consegna bloccate, nuove cartelle trattenute in attesa di una decisione) ed e-mail dei docenti (sola lettura). Ogni versione viene conservata |
| Lettura | ✅ Claude legge ogni file per intero e scrive una nota controllata. Nel semestre dell'autore sono letti 354 file su 356 (gli altri 2 sono in formati che non sa leggere) |
| Wiki, report, biblioteca | ✅ Per corso: consegne con uno stato calcolato, avvisi, esame, argomenti. Un report giornaliero, una biblioteca da sfogliare e un vault di Obsidian |
| Modifiche | ✅ Con un comando, mai modificando un file: aggiungere un corso, un docente o una cartella Drive; i corsi di un nuovo semestre; archiviare un corso finito (controllato una volta a settimana); smettere di raccogliere le e-mail ([guida §6.1](docs/GETTING_STARTED.it.md#61-un-nuovo-semestre)) |
| Esecuzione | ✅ A mano ("run CourseSync" in Claude Code) o come attività pianificata giornaliera nell'app desktop di Claude ([docs/DAILY_RUN.md](docs/DAILY_RUN.md)) |

Dettagli e prossimi passi: [docs/ROADMAP.md](docs/ROADMAP.md).

## Da dove cominciare a leggere

Solo questo file e la guida introduttiva sono tradotti; gli altri documenti sono in inglese. Sei nuovo al progetto (o alla programmazione)? Leggi in quest'ordine:

| # | Documento | Cosa imparerai |
| --- | --- | --- |
| 0 | [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md) | Una riga da incollare in Claude Code: Claude lo configura insieme a te |
| 0 | [docs/GETTING_STARTED.it.md](docs/GETTING_STARTED.it.md) | Come installarlo e configurarlo per i tuoi corsi, a mano |
| 1 | [docs/VISION.md](docs/VISION.md) | Cosa vuole l'utente, in una pagina: ogni altro documento la segue |
| 2 | [docs/PRD.md](docs/PRD.md) | I requisiti numerati |
| 3 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Come è costruito e perché è stato scelto ogni strumento |
| 4 | [docs/SOURCES.md](docs/SOURCES.md) | Le fonti, la raccolta, le modifiche online, i caricamenti degli studenti |
| 5 | [docs/WIKI.md](docs/WIKI.md) | Come vengono letti i file, la wiki, il report giornaliero |
| 6 | [docs/DAILY_RUN.md](docs/DAILY_RUN.md) | Cosa succede in un'esecuzione e come vengono gestiti gli errori |
| 7 | [docs/ROADMAP.md](docs/ROADMAP.md) | Cosa è fatto, cosa viene dopo |
| 8 | [docs/TESTING.md](docs/TESTING.md) | Come verifichiamo che funzioni |
| — | [docs/DECISIONS.md](docs/DECISIONS.md) | Perché le cose sono come sono |
| — | [docs/GLOSSARY.md](docs/GLOSSARY.md) | Ogni termine spiegato in parole semplici |
| — | [CLAUDE.md](CLAUDE.md) | Regole di lavoro per Claude (l'IA che lo costruisce e lo esegue) |


## Avvio rapido

La configurazione completa, passo per passo, è in [docs/GETTING_STARTED.it.md](docs/GETTING_STARTED.it.md). In breve: tutti i comandi si eseguono in PowerShell dalla tua cartella CourseSync.

Installa tutto con un solo comando. Crea un ambiente Python privato con l'unico pacchetto del programma (Playwright, per il portale), controlla il tuo computer, propone di installare i due strumenti gratuiti che aprono i file dei corsi (Poppler e LibreOffice) ed esegue i test. Si può rieseguire senza rischi, e dopo `git pull` aggiorna tutto:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Trova i tuoi corsi e scrivi l'elenco dei corsi (si apre una finestra di Chrome; accedi tu):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

Accedi ancora una volta, così le esecuzioni successive potranno accedere da sole. Lascia **non** spuntata la casella "Do not remember login" e sostituisci `YOUR_SOURCE_ID` con un qualsiasi ID `polito_…` dalla risposta di `school-setup`:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source YOUR_SOURCE_ID
```

Poi apri Claude Code nella cartella e scrivi **run CourseSync**.

Esegui tutti i test automatici:

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

## Leggere in Obsidian

`data/vault/` è un vault di [Obsidian](https://obsidian.md) ordinato con cinque cartelle (D50, D51):

| Cartella | Cos'è | Chi la scrive |
| --- | --- | --- |
| `library` | i file originali dei corsi, per corso e cartella (sola lettura) | il programma |
| `reports` | i report delle esecuzioni; **`LATEST.md`** è il più recente | Claude |
| `wiki` | riassunti: **`INDEX.md`** → per ogni corso consegne, esame, argomenti, avvisi, una nota per file | Claude |
| `my-work` | il lavoro tuo e del tuo gruppo per le consegne (vedi sotto) | tu; Claude solo `STATUS.md`, `README.md` e, se glielo chiedi, file nuovi in una nuova cartella sua dentro `drafts/` |
| `my-notes` | i tuoi appunti | solo tu |

`library`, `reports`, `wiki` e `my-work` sono **junction**: cartelle-collegamento di Windows che mostrano le cartelle vere in `data/`. Nulla viene copiato, quindi il vault è sempre aggiornato e non occupa spazio in più.

Configuralo una volta (si può rieseguire; non cancella mai nulla), poi in Obsidian scegli **Open folder as vault** → la tua cartella `CourseSync\data\vault`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1
```

Buono a sapersi:
- Scrivi solo in `my-notes` e `my-work`. Ogni esecuzione riscrive `wiki` e `reports`, quindi le tue modifiche lì andrebbero perse o verrebbero segnalate da `wiki-check`.
- I link nei report e nella wiki funzionano in Obsidian; i PDF si aprono dentro Obsidian. I link a una *sezione* di una pagina aprono la pagina dall'inizio: scorri o usa Ctrl+F.
- Lascia disattivata l'opzione di Obsidian "Automatically update internal links" (lo script di configurazione la imposta), così rinominare un file non riscrive mai la wiki.

## Il mio lavoro (consegne)

`data/my-work/` contiene il lavoro tuo e del tuo gruppo, così Claude può vedere cosa è fatto e aiutarti con ciò che viene dopo (D51). Una cartella per corso (i nomi brevi della wiki: `up`, `history`, …), una cartella per consegna:

```text
my-work/history/exercise-1/
  STATUS.md      cos'è, scadenza, gruppo, fatto / da fare
  drafts/        draft-1.docx, draft-2.docx, …  (tutti conservati, anche quelli non usati)
  references/    materiale che hai consultato: PDF, file Word, articoli, screenshot
  submitted/     la versione finale esattamente come l'hai consegnata
```

- Un corso fatto di moduli (come un atelier) ha una cartella per ogni modulo, per gli esercizi di quel modulo, e una per tutto il corso, per lavori come il progetto finale del gruppo (lo Studio C dell'autore: `aud`, `up`, `statistics` e `studio-c`). Corrisponde alla wiki, quindi la consegna per `my-work/<corso>/…` è sempre in `wiki/<corso>/assignments.md`.
- `my-work/README.md` contiene le informazioni su di te che Claude legge per prime: il tuo gruppo e i codici delle consegne. Avvisa Claude quando qualcosa lì cambia.
- Crea tu la cartella della consegna e mettici i tuoi file. Numera le bozze, così l'ordine è chiaro.
- Copia tu in `references/` ciò che consulti (Claude non tocca mai la tua cartella Download). Claude può leggerlo quando glielo chiedi, come il resto della cartella.
- Quando consegni, metti il file finale in `submitted/` e di' a Claude "History exercise 1 is submitted". Nulla viene spostato o cancellato; la cartella è semplicemente chiusa.
- Chiedi a Claude cose come "aiutami con l'esercizio 2 di UP" o "cosa manca per la relazione di Geomatica?". Claude legge la consegna dalla wiki e i tuoi file qui, solo quando glielo chiedi. Non modifica mai i tuoi file; scrive solo `STATUS.md` e, se glielo chiedi, file nuovi in una nuova cartella dentro `drafts/`.

`STATUS.md` è fatto così (Claude può crearlo per te):

```markdown
# History — Exercise 1

- **Status:** In progress            (later: Submitted 2026-11-03)
- **Brief:** [Assignments](../../../wiki/history/assignments.md)
- **Due:** 2026-11-05 (source: the wiki's assignments page)
- **Group:** me, …

## Done
- …

## To do
- …
```

## Struttura delle cartelle

```text
CourseSync/
  README.md            questo file, in inglese
  README.zh-CN.md      lo stesso in cinese semplificato
  README.it.md         lo stesso in italiano
  CLAUDE.md            regole di lavoro per Claude
  docs/                documenti di progetto (in inglese; la guida introduttiva anche in cinese e italiano)
  config/              modelli (*.example.json) + i tuoi sources.local.json e mail.local.json (scritti da school-setup; non in Git)
  src/coursesync/      il programma Python
  scripts/             punti di avvio ed esecuzione dei test
  tests/               test automatici
  data/                database, originali, wiki, report, biblioteca, my-work, vault di Obsidian (non in Git)
  validation/          prove da verifiche reali (non in Git)
```

## Privacy

Il materiale didattico è "solo per uso didattico, vietata la diffusione". I caricamenti degli altri studenti non vengono mai raccolti. `data/`, `validation/` e `config/*.local.json` sono elencati in `.gitignore`, quindi non vengono mai inclusi nei commit. Non pubblicare mai file dei corsi, la wiki o i report.
