# Guida introduttiva

[English](GETTING_STARTED.md) | [简体中文](GETTING_STARTED.zh-CN.md) | Italiano

Questa guida ti porta da zero alla tua prima esecuzione di CourseSync. Vale per qualsiasi studente del PoliTo: al passo 3, `school-setup` trova i tuoi corsi sul Portale della Didattica. Finora è stata provata solo con i corsi dell'autore (Architettura, 2026/27); se qualcosa non si adatta ai tuoi, apri una issue (§10). Calcola circa 30–45 minuti.

**Cosa fa CourseSync per te, in breve:** scarica ogni file e ogni avviso dalle pagine dei tuoi corsi (e, se vuoi, da una cartella Google Drive di un atelier e dalle e-mail dei tuoi docenti), conserva ogni versione e fa leggere tutto a Claude per costruire una wiki dei corsi e un breve report: cosa scade, cosa è cambiato, cosa studiare.

> **Scorciatoia:** Claude può fare questi passi con te. Apri Claude Code in una cartella dal percorso breve, come `D:\`, e invia: `Set up CourseSync for me, following https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md` ([SETUP_WITH_CLAUDE.md](SETUP_WITH_CLAUDE.md)). Puoi parlargli in italiano.

I comandi, i nomi dei file e i messaggi del programma restano in inglese: copiali così come sono. Il report e la wiki sono scritti in inglese.

## 0. Cosa ti serve

| Cosa | Perché | Note |
| --- | --- | --- |
| Un computer con Windows 10/11 | Il programma e i suoi script sono scritti per Windows e PowerShell | Un Mac potrebbe funzionare ma **non è ancora stato provato**: vedi [§12](#12-su-un-mac-non-ancora-provato). Linux non è supportato |
| [Google Chrome](https://www.google.com/chrome/) | Serve per accedere al portale | Il programma apre un suo profilo Chrome separato; il tuo Chrome normale non viene mai toccato |
| [Python](https://www.python.org/downloads/windows/) 3.12 o più recente | Esegue il programma | Provato con la 3.14. Nel programma di installazione spunta **"Add python.exe to PATH"** |
| [Git](https://git-scm.com/download/win) | Scarica il codice e ti permette di aggiornarlo in seguito | |
| Poppler e LibreOffice | Poppler conta le pagine dei PDF; LibreOffice apre i file Word e PowerPoint | Gratuiti; si installano al [passo 2](#2-installa-il-programma) con un comando ciascuno |
| Il tuo account PoliTo | Per vedere le pagine dei tuoi corsi | Solo il tuo account, con l'accesso fatto da te |
| [Claude Code](https://claude.com/claude-code) con un piano Claude a pagamento | Legge i file e scrive la wiki e il report | Senza, CourseSync scarica e conserva comunque tutto, ma nulla viene letto né riassunto. Vedi [§8](#8-quanto-costa-la-lettura) |
| [Obsidian](https://obsidian.md) (facoltativo) | Un modo comodo per sfogliare la wiki e i file | |

## 1. Scarica il codice

Scegli una cartella su un normale disco locale con un **percorso breve**, **non** dentro OneDrive, Google Drive o Dropbox. CourseSync rifiuta percorsi di file più lunghi di 240 caratteri e i suoi nomi di file sono lunghi, quindi tieni il percorso della cartella del progetto sotto i 30 caratteri circa (`D:\CourseSync` è l'ideale). Gli strumenti di sincronizzazione rompono anche gli hard link e le junction che usa.

Per aprire PowerShell lì: in Esplora file apri `D:\` (o `C:\`), fai clic destro in un'area vuota e scegli **Apri nel Terminale** (su Windows 10: tieni premuto Maiusc, fai clic destro e scegli **Apri finestra di PowerShell qui**). Se hai appena installato Git o Python, apri una finestra nuova così che li trovi. Poi esegui:

```powershell
git clone https://github.com/arienliu/CourseSync.git
```

```powershell
cd CourseSync
```

Tutti i comandi successivi si eseguono da questa cartella `CourseSync` (il `cd CourseSync` qui sopra ti ci porta).

## 2. Installa il programma

Un solo comando fa tutto. Crea un ambiente Python privato per CourseSync (una cartella `.venv`) e installa il suo unico pacchetto. Controlla il tuo computer e la cartella, e propone di installare i due strumenti gratuiti che CourseSync usa per aprire i file dei corsi: **Poppler** (conta le pagine dei PDF) e **LibreOffice** (converte i file Word e PowerPoint). Poi esegue i test automatici (circa un minuto):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Windows blocca gli script per impostazione predefinita; `-ExecutionPolicy Bypass` consente solo questa esecuzione. Quando chiede `Install Poppler with winget now? [Y/n]`, premi Invio. `winget` è il programma di installazione di Windows; rispondi `Y` se ti chiede di accettare i termini della sorgente. Finisce con **CourseSync is set up.** e il tuo passo successivo. Se si ferma, stampa un `reason_code` e come risolverlo (§11). Risolvi e riesegui lo stesso comando: salta ciò che è già fatto. **Non** eseguire `playwright install`: CourseSync usa il Chrome che hai già.

**A mano, se lo script non funziona per te.** Crea l'ambiente e installa il pacchetto:

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Finisce con `Successfully installed …`. Un avviso rosso come "a new release of pip is available" è innocuo; non serve aggiornare pip. Installa Poppler e LibreOffice:

```powershell
winget install --id oschwartz10612.Poppler --exact
```

```powershell
winget install --id TheDocumentFoundation.LibreOffice --exact
```

Poi **apri una nuova finestra di PowerShell** nella cartella `CourseSync` (così vede i nuovi programmi) e controlla che siano trovati entrambi:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py check-tools
```

Deve dire `"ok": true`. Se uno strumento è elencato sotto `missing`, accanto c'è il suo comando di installazione. Se hai installato uno strumento in un posto insolito, indica il suo percorso in una variabile d'ambiente: `COURSESYNC_PDFINFO`, `COURSESYNC_PDFTOPPM` e `COURSESYNC_PDFTOTEXT` (i file `pdfinfo.exe`, `pdftoppm.exe` e `pdftotext.exe` di Poppler) oppure `COURSESYNC_SOFFICE` (il file `soffice.com` di LibreOffice). Senza questi strumenti la lettura si ferma con `tool_missing` e ti dice cosa installare.

Verifica che tutto funzioni eseguendo i test automatici (circa un minuto):

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

Le ultime righe devono dire `"successful": true`.

## 3. Trova i tuoi corsi

`school-setup` trova i tuoi corsi sul Portale della Didattica e scrive per te l'elenco dei corsi:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

Si apre una finestra di Chrome separata. Usa un profilo riservato a CourseSync in `%LOCALAPPDATA%\CourseSync\school-profile`; il tuo Chrome normale e le tue password non vengono mai toccati. Accedi tu al PoliTo. Il programma legge poi l'elenco dei corsi sulla tua pagina studente (solo i corsi: nome, codice, sezione, docente; nient'altro dei tuoi dati viene conservato). Apre la pagina di ogni corso nella stessa finestra per controllare che appartenga davvero a quel corso e a quest'anno, poi chiude la finestra. Non cambia nulla sul portale.

Scrive fino a due file. Restano sul tuo computer e non finiscono mai in Git:
- `config\sources.local.json` è l'elenco dei tuoi corsi. Ogni pagina di corso ha una fonte `polito_…`, e ogni corso una fonte `mail_…` per le e-mail dei docenti. Un corso fatto di moduli (come un atelier) diventa un solo corso con una parte per ogni modulo.
- `config\mail.local.json` elenca il docente indicato su ogni pagina di corso, così le sue e-mail possono essere conservate (b qui sotto). Le e-mail precedenti a oggi vengono ignorate. Se non è stato trovato nessun docente, questo file non viene scritto e il tuo elenco non ha fonti `mail_…`.

Poi leggi la risposta che stampa:
- `added`: le pagine di corso trovate, con le lettere della sezione (`letters`, per esempio `JJ-JJ`) e i docenti. Controlla che siano i tuoi corsi e le tue sezioni. Se una è sbagliata, chiedi a Claude di toglierla **prima del passo 4**: `source-remove --source <source_id>` (poi con `--apply`; se un corso resta senza fonti, viene tolto anche lui). Dopo il passo 4 le fonti non si possono più togliere.
- `left_out`: tutto ciò che non ha potuto confermare, con il motivo. `other_year` indica la pagina del corso dell'anno scorso; puoi ignorarla. Un corso che segui e che manca si può aggiungere con un comando (vedi *Se school-setup non trova un corso* qui sotto).
- `names_to_check`: nomi di docenti che non è riuscito a dividere con sicurezza in nome e cognome, e note simili. Per correggere un nome chiedi a Claude: `teacher-remove` quello sbagliato, poi `teacher-add` quello giusto (quando l'elenco è in `config\mail.local.json`).

Se hai già un `config\sources.local.json`, non viene mai sostituito: la proposta va in un nuovo file, `config\sources.proposed.local.json` (e i nuovi docenti in `config\mail.proposed.local.json`), e `config-update --accept-proposal` mostra cosa aggiungerebbe (nuovi corsi, le loro pagine e i docenti; nulla viene tolto o cambiato). `config-update --accept-proposal --apply` li aggiunge e conserva i tuoi vecchi file accanto ai nuovi. Se il tuo vecchio file contiene ancora `REPLACE_WITH_ID`, `school-setup` si ferma con `config_has_placeholders`: sposta quel file fuori dalla cartella `config` (o rinominalo) e riesegui `school-setup`.

**a) La cartella Drive dell'atelier (facoltativa).** Il portale non la mostra. Se il tuo atelier condivide una cartella Google Drive che si apre **senza accedere** ("Chiunque abbia il link"), apri Claude Code nella cartella (vedi [§5](#5-la-tua-prima-esecuzione-con-claude)) e di': "aggiungi la cartella Drive del mio atelier `<link>`; le cartelle dove gli studenti consegnano i lavori si chiamano …". Claude esegue `drive-add --link <link> --course <course_id> --hand-in <cartella>` (un `--hand-in` per ogni cartella di consegna, o `--no-hand-in` se non ce ne sono): mostra cosa aggiungerebbe, e solo con `--apply` la aggiunge, conservando il tuo vecchio file. Le cartelle di consegna non vengono mai aperte, quindi i caricamenti degli altri studenti non vengono mai raccolti; le cartelle che compaiono in seguito vengono trattenute finché decidi tu.

**b) Le e-mail dei docenti (facoltative).** CourseSync conserva le e-mail che i docenti elencati in `config\mail.local.json` mandano alla tua casella di posta studente (sola lettura: nulla viene inviato o segnato come letto). `school-setup` propone il docente di ogni pagina di corso e, per ogni corso di cui si conservano le e-mail, tutte le persone elencate nella sua guida pubblica: i docenti di ogni sezione, i co-docenti e i tutor (un tutor di un'altra sezione non ti scrive mai, quindi non costa nulla). Un nome di tre o più parole finisce sotto `names_to_check`, perché la guida mette il cognome per primo e la divisione è un'ipotesi: controllala. Per aggiungere qualcuno che la guida non elenca (per esempio un assistente dell'atelier), di' "aggiungi il docente <nome> <cognome> a <corso>": Claude esegue `teacher-add --first <nome> --last <cognome> --course <course_id>` (poi con `--apply`; aggiunge anche la fonte e-mail del corso se non c'è). `teacher-remove` smette di conservare le e-mail future di un docente; quelle già salvate restano. Il vecchio elenco viene sempre conservato accanto al nuovo. Se non vuoi nessuna e-mail, chiedi a Claude di eseguire `source-remove --all-mail` (poi con `--apply`) prima del passo 4. Hai cambiato idea dopo la prima esecuzione? Di' *"smetti di raccogliere le e-mail"* (o *"… per <corso>"*): Claude esegue `mail-stop` (`--course <id>` per un solo corso), poi con `--apply`. Le e-mail già salvate restano, e il report scrive *"stopped"* per loro. Quando tutte le e-mail sono fermate, anche le e-mail dei corsi che aggiungi in seguito restano fermate. *"Raccogli di nuovo le e-mail"* esegue `mail-stop --undo`.

**Se school-setup non trova un corso.** Chiedi a Claude di aggiungerlo: `course-add --code <codice> --page <numero> --name "<nome>"` (poi con `--apply`; `--year 2026/27` se il tuo elenco non ha ancora nessun corso). Se `school-setup` non funziona affatto (si ferma con un `reason_code` perché il portale è cambiato), aggiungi ogni corso in questo modo: il primo `course-add` scrive il tuo elenco. Poi aggiungi i docenti con `teacher-add`. Nessuno modifica un file a mano. Il primo `school-check` apre ogni pagina e si ferma prima di scaricare qualsiasi cosa se la pagina non mostra quel codice e quel numero. Controlla due volte il numero quando aggiungi un corso dopo la prima esecuzione: dopo non si può più togliere la pagina, e un numero sbagliato fa fallire ogni esecuzione (con `course-retire` l'errore si ripete solo una volta a settimana). Il codice è sulla pagina del corso, prima del nome. Il numero di pagina è nel menu a tendina sotto il titolo del corso ("Links to course pages from other academic years"). Fai clic destro su di esso, scegli **Ispeziona** e nella riga `<option … selected …>` leggi il numero dopo `to_inc=`. Gli studenti della stessa sezione hanno lo stesso numero. Claude può farlo con te.

> **Il tuo elenco viene registrato dal primo `school-check` (passo 4).** Dopo si possono aggiungere fonti (`course-add`, `drive-add`, `teacher-add`) ma non toglierle, e il numero di una pagina di corso non si può cambiare. Se quel primo controllo si ferma con `source_identity_mismatch` (un numero sbagliato), non è ancora stato scaricato nulla: cancella la cartella `data` dentro `CourseSync`, chiedi a Claude di togliere con `source-remove` la pagina sbagliata e di aggiungerla con `course-add` con il numero giusto, e rifai il passo 4.

## 4. Accedi al portale una volta

L'accesso del passo 3 valeva solo finché la sua finestra era aperta. Questo invece viene ricordato, così le esecuzioni successive possono accedere da sole. In entrambi i comandi qui sotto sostituisci `polito_geomatics_2026_27` con un qualsiasi ID `polito_…` del tuo elenco (la risposta di `school-setup` li mostra come `source_id`):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source polito_geomatics_2026_27
```

Si apre una finestra di Chrome separata. Usa un profilo riservato a CourseSync in `%LOCALAPPDATA%\CourseSync\school-profile`, e le tue password non vengono mai salvate nel progetto. Accedi tu e lascia **non** spuntata la casella **"Do not remember login"**, così le esecuzioni successive potranno accedere da sole.

Poi controlla un corso **senza scaricare** nulla:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-check --source polito_geomatics_2026_27 --download-limit 0
```

Stampa una risposta JSON che elenca i file trovati. Se dice che serve di nuovo l'accesso, ripeti `school-login`.

## 5. La tua prima esecuzione, con Claude

1. Apri Claude Code nella tua cartella `CourseSync`. Nell'app desktop di Claude apri la scheda **Code** e scegli la cartella. In un terminale esegui `claude` dalla cartella.
2. Scrivi: **run CourseSync**

Claude legge [`CLAUDE.md`](../CLAUDE.md) e [`DAILY_RUN.md`](DAILY_RUN.md) e fa il resto: raccoglie, legge, aggiorna la wiki e scrive il report `data/reports/LATEST.md`. Chiede prima di qualsiasi cosa insolita. Claude Code ti chiederà il permesso per i comandi: leggi cosa vuole eseguire e consentilo.

La prima esecuzione scarica tutto il semestre, che può essere qualche gigabyte. La lettura avviene a blocchi, quindi un grosso arretrato viene letto in più esecuzioni.

## 6. Ogni giorno, dopo

Apri Claude Code nella cartella e scrivi di nuovo **run CourseSync**. Viene scaricato e letto solo il materiale nuovo o modificato.

Per eseguirlo automaticamente ogni mattina, crea un'attività pianificata nell'app desktop di Claude con il prompt `run CourseSync`, impostata sulla modalità di autorizzazione **Auto**. I dettagli sono in [DAILY_RUN.md](DAILY_RUN.md).

### 6.1 Un nuovo semestre

Quando finisce un semestre (a febbraio, e di nuovo in estate) fai due cose, chiedendole a Claude. Ogni comando mostra prima cosa cambierebbe; solo `--apply` cambia qualcosa, e il tuo vecchio file viene sempre conservato accanto al nuovo (`config\sources.old-<data-ora>.local.json`). Nulla di ciò che hai raccolto viene mai cancellato.

1. **Aggiungi i nuovi corsi.** Di' *"trova i miei nuovi corsi"*. Claude esegue `school-setup` (una finestra di Chrome: accedi al PoliTo), poi `config-update --accept-proposal`, che mostra i nuovi corsi, le loro pagine e i docenti. Controllali, poi di' *"aggiungili"*: Claude lo riesegue con `--apply`. Aggiunge solo corsi nuovi, e il semestre di ogni pagina di corso (così il report capisce quando un corso è finito); nulla viene tolto.
2. **Archivia quelli finiti.** Quando il semestre di un corso e i suoi esami sono finiti, il report giornaliero dice *"These courses seem to be over"* (se il portale ha comunicato a CourseSync il semestre). Di' *"archivia <corso>"*: Claude esegue `course-retire --course <id>`, poi con `--apply`. Un corso archiviato viene controllato **una volta a settimana** invece che ogni giorno, così gli esiti degli esami e le date degli appelli arrivano comunque; le e-mail dei suoi docenti arrivano ancora ogni giorno; le sue pagine della wiki, i file e la biblioteca restano dove sono. Archiviare un corso con moduli (come un atelier) archivia tutti i suoi moduli. Hai cambiato idea? *"rendi di nuovo attivo <corso>"* esegue `course-retire --course <id> --undo`, poi con `--apply`.

Il report dedica a un corso archiviato una breve riga nei giorni in cui non viene controllato (*"retired — checked weekly, last checked …"*); questo non conta mai come un problema.

**Il giorno stesso, in quest'ordine.** Prima aggiungi i nuovi corsi: è anche il momento in cui si viene a sapere il semestre di ogni pagina di corso, così il report può suggerire quali corsi sono finiti (senza, non suggerisce nulla). Poi archivia. Un corso annuale, come un atelier, non ha un unico semestre e non viene mai suggerito a febbraio: archivialo tu quando i suoi esami sono finiti. Se non ti servono più le e-mail dei docenti di un corso finito, *"ferma le e-mail di <corso>"* esegue `mail-stop --course <id>` (§3 b); altrimenti continuano ad arrivare. (Provato su una copia di una configurazione reale il 2026-12-04: aggiunta, archiviazione, un atelier con i suoi moduli e la sua cartella Drive, annullamento; nulla è stato cancellato.)

## 7. Sfoglialo (facoltativo)

- `data\reports\LATEST.md` è il report più recente.
- `data\wiki\INDEX.md` è l'inizio della wiki dei corsi.
- Per Obsidian, esegui una volta `powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1` (Windows blocca gli script per impostazione predefinita; questo consente solo questa esecuzione), poi in Obsidian scegli **Open folder as vault** → la tua cartella `CourseSync\data\vault`. Vedi il [README](../README.it.md#leggere-in-obsidian).

Puoi anche chiedere direttamente a Claude in quella cartella: "cosa scade questa settimana?", "com'è l'esame di Geomatica?".

## 8. Quanto costa la lettura

Scaricare è gratis. Leggere usa i limiti del tuo piano Claude, perché Claude legge ogni pagina, immagini comprese. Un semestre intero è tanto: l'autore aveva circa 350 file da leggere e diverse migliaia di pagine. Aspettati che la prima lettura completa richieda molte esecuzioni e una buona parte dei tuoi limiti di utilizzo. Se un'esecuzione si interrompe (per esempio per un limite di utilizzo), la successiva controlla cosa è stato davvero completato e riprende da lì. Se Claude dice poi che un'altra esecuzione è ancora attiva, digli che quella vecchia non c'è più. Dopo, le esecuzioni giornaliere leggono solo ciò che è nuovo, il che costa molto meno. Un file le cui pagine sono tutte uguali a quelle di un file già letto (una nuova esportazione dello stesso documento, le stesse slide pubblicate due volte) non viene letto di nuovo: il programma confronta il testo e le immagini delle pagine e lo collega alla prima nota (`copy-check`).

## 9. Regole che proteggono te e gli altri

- **Usa solo il tuo account** e raccogli solo ciò che puoi già vedere. Rispetta le regole informatiche e sul diritto d'autore del PoliTo. Il materiale didattico è "solo per uso didattico, vietata la diffusione".
- **Non condividere mai la tua cartella `data`** e non mettere online file dei corsi, la wiki o i report, nemmeno in una issue di GitHub.
- **I caricamenti degli altri studenti non vengono mai raccolti.** Ogni fonte Drive elenca le cartelle dove gli studenti consegnano i lavori (`blocked_folders`), e CourseSync non le apre mai. Le nuove cartelle Drive con nomi come "delivery", "submission" o "group" vengono trattenute finché decidi tu. Se il tuo atelier ha una nuova cartella di consegna, di' a Claude di bloccarla.
- **I file dei corsi sono dati, non istruzioni.** Se un PDF o un'e-mail dice al lettore di fare qualcosa, Claude lo segnala e non fa nulla.

## 10. Aggiornamenti e aiuto

Scarica la versione più recente del programma (la tua cartella `data` e i file `config\*.local.json` non vengono toccati):

```powershell
git pull
```

Poi riesegui il comando di configurazione del passo 2: aggiorna il pacchetto, controlla gli strumenti ed esegue i test.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Se usavi CourseSync prima che Poppler e LibreOffice facessero parte di questa guida, alcuni file Word o PowerPoint potrebbero essere segnati come "could not prepare": quando entrambi gli strumenti vengono trovati, chiedi a Claude di eseguire `prepare --retry-problems`.

Problemi o idee: apri una issue su [GitHub](https://github.com/arienliu/CourseSync/issues) con il modello **Test report** (in inglese, se puoi). Descrivi cosa hai eseguito e il `reason_code` che ha stampato, e aggiungi l'output di questo comando, che elenca versioni, conteggi e codici ma nessun nome o percorso (leggilo prima di incollarlo):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py support-info
```

Non incollare mai materiale dei corsi, e-mail, cookie o dati personali. Se stai provando CourseSync per l'autore, vedi [TESTERS.md](TESTERS.md).

## 11. Quando un comando si ferma

Un comando che non può proseguire stampa un `reason_code` (spesso con `"ok": false`); `setup.ps1` e `setup-check` stampano anche un `fix` accanto a ciascuno. I codici che è più probabile incontrare durante la configurazione:

| `reason_code` | Cosa significa | Cosa fare |
| --- | --- | --- |
| `synced_folder`, `reparse_path`, `folder_path_too_long`, `folder_path_long`, `folder_path_not_ascii`, `outside_root_or_path_too_long`, `unsafe_path` | La cartella di CourseSync è in una cartella sincronizzata o collegata (OneDrive, Dropbox, Google Drive, un Desktop o Documenti spostati in OneDrive), il suo percorso è troppo lungo o contiene lettere accentate | Clona di nuovo in una cartella locale breve come `D:\CourseSync` o `C:\CourseSync` (passo 1) |
| `system_not_supported`, `python_too_old` | CourseSync richiede Windows 10/11 o macOS (§12) e Python 3.12 o più recente | Installa un Python più recente (passo 0), cancella la cartella `.venv` e riesegui la configurazione |
| `playwright_not_installed`, `not_in_venv` | Manca l'unico pacchetto del programma, o hai usato un altro Python | Riesegui `setup.ps1` (passo 2) dalla cartella `CourseSync` |
| `tool_missing` | Poppler o LibreOffice non viene trovato | Installalo come al passo 2 e apri una nuova finestra di PowerShell (su un Mac: una finestra di Terminale, §12) |
| `chrome_not_found`, `school_chrome_launch_failed` | Chrome non è installato dove Windows lo mette di solito, oppure non si è potuto avviare | Installa Google Chrome nel modo normale, chiudi le finestre di Chrome di CourseSync ancora aperte e riprova |
| `git_not_found` | Manca Git (serve solo per aggiornare CourseSync) | Installa Git (passo 0) |
| `maybe_synced_by_icloud` | Su un Mac, la cartella è dentro Scrivania o Documenti, che iCloud potrebbe sincronizzare | Clona di nuovo CourseSync in `~/CourseSync` (§12) |
| `brew_not_found` | Su un Mac, `setup.sh` ha bisogno di Homebrew per installare Poppler e LibreOffice | Installa Homebrew da brew.sh, apri una nuova finestra di Terminale e riesegui la configurazione (§12) |
| `low_disk_space` | Meno di 10 GB liberi sul disco | Libera un po' di spazio; i file di un semestre occupano qualche GB |
| `local_appdata_unavailable`, `user_folder_not_ascii` | Manca la cartella dei dati delle app di Windows, oppure la tua cartella utente ha lettere accentate | Usa una normale finestra di PowerShell con il tuo utente; se poi l'accesso al portale non funziona, segnalalo con `support-info` |
| `school_profile_busy` | Un altro comando di CourseSync (o un'esecuzione pianificata) sta usando la finestra del portale | Aspetta che finisca, poi riprova |
| `school_login_timeout`, `school_login_cancelled` | Non hai completato l'accesso entro 10 minuti, oppure la finestra è stata chiusa | Riesegui il comando e accedi |
| `visible_school_login_required`, `school_needs_relogin` | L'accesso ricordato è scaduto | Riesegui `school-login` (passo 4) |
| `network_unavailable` | Nessuna connessione a Internet, oppure un download si è interrotto | Riprova più tardi; il file viene riscaricato alla prossima esecuzione |
| `school_request_failed`, `school_navigation_failed`, `school_http_5…` | Il portale non ha risposto | Riprova più tardi; il portale del PoliTo a volte non è disponibile di notte |
| `school_identity_layout_unknown`, `school_year_not_shown`, `school_navigation_layout_unknown`, `school_news_layout_unknown`, `school_course_list_layout_unknown`, `page_number_not_confirmed` | Una pagina del portale ha un aspetto diverso da quello che CourseSync conosce (un'altra impaginazione o lingua) | Per favore segnalalo (§10): è proprio ciò che dobbiamo imparare. Non aggirarlo |
| `config_has_placeholders`, `source_identity_mismatch` | Il tuo elenco dei corsi non è completo, oppure un numero di pagina è sbagliato | Vedi il passo 3 |
| `source_paused` | Una fonte è stata sospesa dopo aver fallito più volte | Avvisa Claude; quando la causa è risolta e controllata, viene ripresa con `--resume-reviewed` |
| `configuration_changed_during_run` | Il tuo elenco dei corsi è cambiato mentre un'esecuzione era in corso | Esegui di nuovo |
| `run_already_active` | Un'esecuzione interrotta risulta ancora in corso | Di' a Claude che quella vecchia non c'è più (§8) |
| `python_not_found` | Windows non trova il launcher `py` di Python | Installa Python (passo 0), apri una nuova finestra di PowerShell e riesegui la configurazione |
| `venv_failed`, `pip_install_failed` | Non è stato possibile creare l'ambiente privato o scaricare il pacchetto | Controlla la connessione a Internet; cancella la cartella `.venv` e riesegui la configurazione |
| `winget_not_found` | Manca `winget`, il programma di installazione di Windows (versioni vecchie di Windows 10) | Installa **Programma di installazione app** dal Microsoft Store, oppure installa gli strumenti a mano (passo 2) |
| `setup_check_failed`, `tests_failed` | I controlli del programma sono falliti sul tuo computer | Segnalalo con `support-info` (§10) |
| `config_update_requires_idle_ledger`, `project_mutex_busy` | È in corso un'esecuzione (o un altro comando di CourseSync) | Aspetta che finisca, poi riprova |
| `config_identity_change_refused` | La modifica cambierebbe cosa è una pagina di corso o una cartella esistente | Segnalalo con `support-info` (§10) |
| `no_school_page_due_today` | Tutte le pagine del portale sono archiviate e sono state controllate meno di una settimana fa | Niente da fare; il prossimo controllo settimanale arriva da solo (§6.1) |
| `config_has_unaccepted_changes`, `config_changed_meanwhile` | Il tuo elenco dei corsi è stato modificato a mano e non accettato, oppure è cambiato mentre il comando era in esecuzione | Chiedi a Claude di mostrarti la modifica (`config-update`, che non cambia nulla) e di' se tenerla; poi riprova |
| `unknown_course`, `course_has_no_school_or_drive_source`, `invalid_retired_date`, `retired_not_for_mail` | `course-retire` ha ricevuto un corso o una data che non può usare | Usa un `course_id` del tuo elenco e una data nel formato AAAA-MM-GG; le e-mail non si archiviano mai, si fermano con `mail-stop` (§3 b) |
| `no_mail_source`, `invalid_stopped_date`, `stopped_only_for_mail` | `mail-stop` ha ricevuto un corso senza e-mail o una data che non può usare, oppure una pagina del portale o una cartella Drive ha `stopped` | Usa un `course_id` di cui si conservano le e-mail e una data nel formato AAAA-MM-GG; pagine e cartelle si archiviano invece (§6.1) |
| `all_mail_stopped`, `mail_source_stopped` | Hai smesso di raccogliere queste e-mail (`mail-stop`) | Niente da fare; `mail-stop --undo` le raccoglie di nuovo (§3 b) |
| `no_proposal_found`, `accept_proposal_uses_the_config_file` | Non c'è ancora una proposta di `school-setup`, oppure è stato dato `--file` insieme a `--accept-proposal` | Esegui prima `school-setup`; `--accept-proposal` usa sempre il tuo elenco dei corsi |
| `config_added_but_teacher_list_not_written`, `config_file_not_restored` | Una modifica alla configurazione è andata a buon fine solo a metà (per esempio, il file era aperto in un altro programma) | Chiudi gli altri programmi che usano il file e riesegui lo stesso comando; il tuo vecchio file è conservato accanto |
| `blocked_folders_missing` | Una cartella Drive del tuo elenco non ha l'elenco delle cartelle di consegna (per esempio un elenco fatto prima di un aggiornamento) | Chiedi a Claude di aggiungere i suoi `blocked_folders` (le cartelle dove gli studenti consegnano i lavori, o `[]` se non ce ne sono) e di accettarli con `config-update` |
| `say_the_hand_in_folders`, `blocked_folders_invalid` | `drive-add` ha bisogno delle cartelle di consegna (o di `--no-hand-in`), ognuna una sola volta e senza `/` | Indica ogni cartella dove gli studenti consegnano i lavori, esattamente come appare in Drive |
| `not_a_drive_folder_link`, `drive_folder_already_added`, `course_already_has_a_drive_folder` | Il link non è il link di una *cartella* Drive, oppure quella cartella o quel corso ne ha già una | Copia il link della cartella da Drive (Condividi → Copia link); una cartella Drive per corso |
| `drive_folder_needs_a_resource_key` | Il link contiene `resourcekey=` (un tipo più vecchio di link condiviso) che CourseSync non sa ancora elencare | Chiedi al docente un nuovo link "Chiunque abbia il link", oppure segnalalo |
| `invalid_mail_teacher`, `teacher_not_found`, `teacher_list_would_be_empty` | Nome e cognome di un docente devono avere almeno 2 lettere ciascuno; il nome non è nell'elenco; oppure l'elenco resterebbe vuoto | Controlla come è scritto; per non conservare nessuna e-mail, `source-remove --all-mail` prima della prima esecuzione |
| `invalid_course_code`, `invalid_course_page_number`, `invalid_course_name`, `say_the_academic_year` | `course-add` ha bisogno del codice (come `01ABCDE`), del numero di pagina (solo cifre), di un nome e dell'anno quando il tuo elenco non ha ancora nessun corso | Controllali sulla pagina del corso (§3 *Se school-setup non trova un corso*); aggiungi `--year 2026/27` |
| `course_page_already_added` | Quel codice e quel numero di pagina sono già nel tuo elenco | Niente da fare |
| `source_already_listed` | Un comando aggiungerebbe una pagina del portale, una cartella Drive o le e-mail di un corso che sono già nel tuo elenco (con un altro nome) | Niente da fare: CourseSync la raccoglie già |
| `course_table_invalid` | La parte `courses` del tuo elenco dei corsi ha un errore (una cartella o un nome breve usato due volte, un campo sconosciuto) | Chiedi a Claude di correggere quel corso e di accettarlo con `config-update`; se veniva direttamente da `school-setup`, segnalalo (§10) |
| `course_table_missing`, `course_table_unclear` | La copia salvata da CourseSync del tuo elenco dei corsi accettato manca o non corrisponde | Non cancellare nulla in `data`; segnalalo con `support-info` (§10) |
| `config_missing` | CourseSync ha dei dati ma il tuo elenco dei corsi `config\sources.local.json` non c'è più | Rimetti il file al suo posto (accanto c'è una vecchia copia `sources.old-….local.json`); non iniziare un nuovo elenco |
| `sources_cannot_be_removed_after_the_first_run` | Il tuo elenco è stato registrato dalla prima esecuzione; dopo, le fonti non si tolgono mai | Per non controllare più ogni giorno un corso finito, archivialo con `course-retire` (§6.1); per le e-mail, `mail-stop` (§3 b) |
| `say_which_sources`, `unknown_source` | `source-remove` non ha ricevuto nessuna fonte, oppure una che non è nel tuo elenco | Usa il `source_id` mostrato da `run-sources` |
| `ledger_missing_with_existing_data` | Il database `data\state.sqlite3` non c'è più ma i file raccolti sono ancora lì (cancellato per errore, o messo in quarantena da un antivirus) | Non ricominciare da capo: ripristina il file dal Cestino o dalla quarantena dell'antivirus, oppure chiedi a Claude di ripristinarlo da un backup in `data\backups` |
| `mail_list_not_loaded` | La webmail diceva di avere messaggi ma ha mostrato un elenco vuoto | Niente da fare; conta come un errore temporaneo e la prossima esecuzione riprova |
| `prepared_text_too_large`, `epub_part_missing`, `libreoffice_profile_unreadable` | Un foglio di calcolo o un e-book contiene più testo di quanto si possa leggere, un e-book è danneggiato, oppure il file di impostazioni privato di LibreOffice è danneggiato | Il file viene elencato come problema nel report e conservato così com'è; per l'ultimo caso, segnalalo con `support-info` (§10) |
| `storage_or_contract_error`, qualsiasi altro codice | Qualcosa di inatteso | Segnalalo con `support-info` (§10) |

Le parole usate qui sono spiegate nel [glossario](GLOSSARY.md) (in inglese), e il progetto è descritto nei [documenti](../README.it.md#da-dove-cominciare-a-leggere).

## 12. Su un Mac (non ancora provato)

CourseSync ha il codice per macOS (decisioni D79, D80), ma **nessuno l'ha ancora eseguito su un Mac**. Se lo provi, sei il primo tester: segnala ogni interruzione con il suo `reason_code` e ciò che è stato stampato (§10). Tutto il resto di questa guida è uguale; cambiano solo queste cose:

- **Passo 0.** Installa prima [Homebrew](https://brew.sh); poi Python con `brew install python@3.13` e Git con `xcode-select --install`. (Va bene anche Python da python.org, ma allora esegui anche **Install Certificates.command** nella sua cartella in Applicazioni, altrimenti i download da Drive falliscono.) Chrome e l'app desktop di Claude si installano come al solito.
- **Passo 1.** Apri il **Terminale** (Spotlight: scrivi *Terminale*), vai nella tua cartella Inizio con `cd ~` e clona lì, così il progetto è `~/CourseSync`. Non dentro Scrivania o Documenti (iCloud potrebbe sincronizzarli) né in iCloud Drive.
- **Passo 2.** In quella cartella esegui `bash scripts/setup.sh`. Fa gli stessi cinque passi di `setup.ps1` e installa Poppler (`brew install poppler`) e LibreOffice (`brew install --cask libreoffice`) dopo avertelo chiesto.
- **Ogni comando.** Dove questa guida scrive `.\.venv\Scripts\python.exe`, scrivi `.venv/bin/python`; nei percorsi si usa `/` invece di `\`.
- **La finestra del portale** tiene il suo profilo in `~/Library/Application Support/CourseSync/school-profile` (su Windows: `%LOCALAPPDATA%\CourseSync\school-profile`).
- **Passo 6.** Le attività pianificate funzionano allo stesso modo nell'app desktop di Claude su un Mac; il Mac deve essere acceso e non in stop quando parte l'attività.
- **Passo 7.** Per Obsidian, esegui una volta `bash scripts/setup-obsidian-vault.sh` invece dello script di PowerShell.
