"""
i18n Task Detection — Language-aware keyword registry and prompt templates.

This module provides a dependency-free, data-driven replacement for the
hard-coded Turkish-only regexes scattered across the orchestration layer.
It supports EN, TR, DE, FR out of the box and is designed for easy
extension to additional languages.

Usage:
    from core.i18n_task_keywords import (
        detect_task_language,
        task_text_matches_category,
        get_verification_keywords,
        get_signal_output_keywords,
        get_followup_template,
        resolve_language,
    )
"""

from __future__ import annotations

import re
from typing import Dict, Pattern, Tuple

# ═══════════════════════════════════════════════════════════════════════
# 1. Keyword Registry — per-language, per-category
# ═══════════════════════════════════════════════════════════════════════

INTENT_KEYWORDS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "en": {
        "intent_chat": (
            "what do you think", "which is better", "what do you recommend",
            "brainstorm", "chat", "compare", "difference",
        ),
        "intent_create": (
            "create", "build", "generate", "implement", "scaffold",
            "make", "write", "new function", "new class", "new app",
            "new project", "from scratch", "setup", "set up",
        ),
        "intent_edit": (
            "update", "modify", "change", "replace", "fix", "add",
            "remove", "delete", "rename", "refactor", "edit",
            "patch", "correct", "optimize", "cleanup",
            "via SEARCH_REPLACE", "via WRITE_FILE", "rollback",
            "inject", "corrupt", "repair", "restore", "invalidate",
        ),
        "intent_debug": (
            "debug", "error", "bug", "fix", "why", "problem",
            "issue", "crash", "broken", "not working", "fails",
        ),
        "intent_test": (
            "test", "unit test", "pytest", "smoke test", "integration test",
            "run tests", "verify", "validation",
        ),
        "intent_analyze": (
            "explain", "analyze", "review", "evaluate", "report",
            "what does", "how does", "describe", "inspect",
        ),
    },
    "tr": {
        "intent_chat": (
            "sence", "fikir", "planlayalim", "brainstorm", "sohbet",
            "hangisi daha iyi", "ne onerirsin", "ne dersin", "tavsiye",
            "karsilastir", "farki nedir", "hangisini secmeliyim",
        ),
        "intent_create": (
            "olustur", "create", "build", "generate", "implement",
            "yap", "yaz", "kur", "gelistir", "hazirla", "tasarla",
            "kodla", "uygulama", "site", "website", "api",
            "backend", "frontend", "script", "bot", "oyun",
            "tool", "servis", "modul", "basla", "proje kur",
        ),
        "intent_edit": (
            "ekle", "guncelle", "duzenle", "degistir", "refactor",
            "cleanup", "optimize", "iyilestir", "kaldir", "sil",
            "tasi", "rename", "yeniden adlandir", "ozellik",
            "feature", "buton", "menu", "ayar", "config",
            "endpoint", "fonksiyon", "class", "arayuz", "sayfa",
            "tema", "css", "style",
        ),
        "intent_debug": (
            "duzelt", "fix", "debug", "coz", "hata", "bug",
            "issue", "exception", "traceback", "crash", "cok",
            "don", "timeout", "hata veriyor", "calismiyor",
            "acilmiyor", "bozuldu", "kirildi", "patliyor",
        ),
        "intent_test": (
            "test et", "testleri calistir", "calistir", "run",
            "pytest", "unittest", "verify", "build al", "build et",
            "derle", "compile", "paketle", "package", "release",
            "smoke test", "unit test", "integration test",
            "testler", "test yap",
        ),
        "intent_analyze": (
            "incele", "inceleyip", "analiz et", "analiz", "review",
            "degerlendir", "raporla", "rapor", "detayli rapor",
            "kapsamli rapor", "anlat", "acikla", "ne yapiyor",
            "nasıl calisiyor", "explain", "analyze", "neden",
            "sebebi", "kodlarim", "kodum", "projem", "dosyalar",
        ),
    },
    "de": {
        "intent_chat": (
            "was meinst du", "was ist besser", "empfehlung",
            "brainstorm", "chat", "vergleich", "unterschied",
        ),
        "intent_create": (
            "erstellen", "bauen", "generieren", "implementieren",
            "machen", "schreiben", "neue funktion", "neue klasse",
            "neue app", "neues projekt", "von grund auf",
            "setup", "einrichten",
        ),
        "intent_edit": (
            "aktualisieren", "andern", "ersetzen", "korrigieren",
            "hinzufugen", "entfernen", "loschen", "umbenennen",
            "refactor", "bearbeiten", "optimieren", "bereinigen",
        ),
        "intent_debug": (
            "debuggen", "fehler", "bug", "beheben", "warum",
            "problem", "issue", "absturz", "kaputt", "funktioniert nicht",
        ),
        "intent_test": (
            "testen", "unit test", "pytest", "smoke test",
            "integration test", "tests ausfuhren", "verifizieren",
        ),
        "intent_analyze": (
            "erklaren", "analysieren", "uberprufen", "bewerten",
            "bericht", "was macht", "wie funktioniert", "beschreiben",
        ),
    },
    "fr": {
        "intent_chat": (
            "que penses-tu", "quel est le meilleur", "recommandation",
            "brainstorm", "chat", "comparer", "difference",
        ),
        "intent_create": (
            "creer", "construire", "generer", "implementer",
            "faire", "ecrire", "nouvelle fonction", "nouvelle classe",
            "nouvelle app", "nouveau projet", "de zero",
            "setup", "configurer",
        ),
        "intent_edit": (
            "mettre a jour", "modifier", "changer", "remplacer",
            "corriger", "ajouter", "supprimer", "renommer",
            "refactor", "editer", "optimiser", "nettoyer",
        ),
        "intent_debug": (
            "deboguer", "erreur", "bug", "corriger", "pourquoi",
            "probleme", "issue", "crash", "casse", "ne fonctionne pas",
        ),
        "intent_test": (
            "tester", "unit test", "pytest", "smoke test",
            "integration test", "executer tests", "verifier",
        ),
        "intent_analyze": (
            "expliquer", "analyser", "examiner", "evaluer",
            "rapport", "que fait", "comment fonctionne", "decrire",
        ),
    },
}

TASK_KEYWORDS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "en": {
        "read": (
            # Explicit read/verify — ALWAYS treated as READ_FILE (wins over edit/create)
            "read",
            "show",
            "display",
            "print",
            "cat",
            "view",
            "content of",
            "verify",
            "verification",
            "check",
            "consistency",
            "stale",
            "final verification",
        ),
        "verify": (
            # Ambiguous read/verify — READ_FILE only when NO edit/create verb present
            "explore",
            "discover",
            "inspect structure",
            "validate",
            "validation",
            "integrity",
            "lint",
            "type-check",
            "type check",
            "typecheck",
            "smoke",
            "confirm",
            "ensure",
            "assert",
            "test",
        ),
        "edit": (
            "update",
            "modify",
            "change",
            "replace",
            "fix",
            "add",
            "remove",
            "delete",
            "rename",
            "refactor",
            "edit",
            "patch",
            "correct",
            "detect",
            "report",
            "analyze",
            "investigate",
            "assess",
        ),
        "create": (
            "create",
            "write",
            "new file",
            "generate",
            "make",
            "init",
            "produce",
            "draft",
        ),
        "terminal": (
            "run",
            "execute",
            "terminal",
            "command",
            "shell",
            "cmd",
            "powershell",
            "pytest",
            "unittest",
            "ruff",
            "pyright",
            "run_quality_gate",
            "run_evals",
        ),
        "terminal_wait": (
            "waiting",
            "wait",
            "output",
            "running",
        ),
    },
    "tr": {
        "read": (
            # Explicit read/verify — ALWAYS treated as READ_FILE (wins over edit/create)
            "oku",
            "okuyup",
            "goster",
            "icerig",
            "icerik",
            "icerigini",
            "content of",
            "dogrula",
            "dogrulama",
            "verify",
            "verification",
            "check",
            "consistency",
            "stale",
            "final verification",
        ),
        "verify": (
            # Ambiguous read/verify — READ_FILE only when NO edit/create verb present
            "kontrol",
            "incele",
            "analiz",
            "keşfet",
            "keşif",
            "araştır",
            "yapıyı anla",
            "projeyi tanı",
            "validate",
            "validation",
            "integrity",
            "lint",
            "type-check",
            "type check",
            "typecheck",
            "smoke",
            "confirm",
            "ensure",
            "assert",
            "test",
        ),
        "edit": (
            "guncelle",
            "degistir",
            "duzelt",
            "ekle",
            "kaldir",
            "remove",
            "rename",
            "refactor",
            "edit",
            "replace",
            "fix",
            "patch",
            "tespit",
            "raporla",
            "analiz",
            "incele",
            "degerlendir",
        ),
        "create": (
            "olustur",
            "olustur",
            "yaz",
            "yeni dosya",
            "create",
            "new file",
            "write file",
            "generate",
            "make",
        ),
        "terminal": (
            "calistir",
            "calistir",
            "komut calistir",
            "komut calistir",
            "terminal",
            "pytest",
            "unittest",
            "ruff",
            "pyright",
            "run_quality_gate",
            "run_evals",
        ),
        "terminal_wait": (
            "bekle",
            "bekliyor",
            "bekledi",
            "bekl",
            "cikti",
            "ciktiyi",
            "ckti",
            "cktiyi",
            "calistirdim",
            "calistiriyor",
            "running",
        ),
    },
    "de": {
        "read": (
            # Explicit read/verify — ALWAYS treated as READ_FILE (wins over edit/create)
            "lesen",
            "anzeigen",
            "zeigen",
            "inhalt",
            "uberprufen",
            "prufen",
            "kontrollieren",
            "uberprufung",
            "prufung",
        ),
        "verify": (
            # Ambiguous read/verify — READ_FILE only when NO edit/create verb present
            "validieren",
            "testen",
            "validierung",
            "integritat",
            "lint",
            "smoke",
            "bestatigen",
            "sicherstellen",
            "test",
        ),
        "edit": (
            "aktualisieren",
            "andern",
            "ersetzen",
            "korrigieren",
            "hinzufugen",
            "entfernen",
            "bearbeiten",
            "modifizieren",
        ),
        "create": (
            "erstellen",
            "schreiben",
            "neue datei",
            "generieren",
            "anlegen",
        ),
        "terminal": (
            "ausfuhren",
            "befehl",
            "terminal",
            "kommando",
            "shell",
            "cmd",
            "powershell",
        ),
        "terminal_wait": (
            "warte",
            "ausgabe",
            "laufe",
            "running",
        ),
    },
    "fr": {
        "read": (
            # Explicit read/verify — ALWAYS treated as READ_FILE (wins over edit/create)
            "lire",
            "afficher",
            "montrer",
            "contenu",
            "verifier",
            "verification",
            "controler",
            "verification",
        ),
        "verify": (
            # Ambiguous read/verify — READ_FILE only when NO edit/create verb present
            "valider",
            "confirmer",
            "tester",
            "validation",
            "integrite",
            "lint",
            "smoke",
            "test",
        ),
        "edit": (
            "mettre a jour",
            "modifier",
            "changer",
            "remplacer",
            "corriger",
            "ajouter",
            "supprimer",
            "editer",
        ),
        "create": (
            "creer",
            "ecrire",
            "nouveau fichier",
            "generer",
            "produire",
        ),
        "terminal": (
            "executer",
            "commande",
            "terminal",
            "shell",
            "cmd",
            "powershell",
        ),
        "terminal_wait": (
            "attend",
            "sortie",
            "cours",
            "running",
        ),
    },
}

# ═══════════════════════════════════════════════════════════════════════
# 2. Verification & Signal-Output Keywords (per-language)
# ═══════════════════════════════════════════════════════════════════════

VERIFICATION_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "en": (
        "verify",
        "verification",
        "validate",
        "validation",
        "integrity",
        "lint",
        "type-check",
        "type check",
        "typecheck",
        "smoke",
        "check",
        "confirm",
        "ensure",
        "assert",
        "match",
        "consistent",
        "correct",
        "valid",
        "checksum",
        "checksums",
        "orphan",
        "duplicate",
        "broken",
        "reference",
        "cross-reference",
        "fresh",
        "re-verify",
        "reverify",
        "audit",
        "dogrula",
        "dogrulama",
        "goster",
        "goster",
        "icerik",
        "icerik",
        "icerigini",
        "icerigini",
        "output",
        "ckti",
        "cikti",
        "test",
    ),
    "tr": (
        "dogrula",
        "dogrula",
        "doğrula",
        "dogrulama",
        "dogrulama",
        "doğrulama",
        "goster",
        "goster",
        "göster",
        "icerik",
        "icerik",
        "içerik",
        "icerigini",
        "icerigini",
        "içeriğini",
        "output",
        "ckti",
        "cikti",
        "çıktı",
        "kontrol",
        "incele",
        "analiz",
        "verify",
        "verification",
        "validate",
        "validation",
        "integrity",
        "lint",
        "smoke",
        "test",
        # Ground-truth semantic verification keywords (P3)
        "eslesme",
        "eşleşme",
        "esles",
        "eşleş",
        "tutarli",
        "tutarlı",
        "tutarlilik",
        "tutarlılık",
        "dogru",
        "doğru",
        "gecerli",
        "geçerli",
        "gecerlilik",
        "geçerlilik",
        "yetim",
        "yinelenen",
        "yinelenme",
        "tekrar",
        "bozuk",
        "kirilmis",
        "kırılmış",
        "referans",
        "capraz",
        "çapraz",
        "karsilastir",
        "karşılaştır",
        "karsilastirma",
        "karşılaştırma",
        "taze",
        "yeni",
        "yeniden dogrula",
        "yeniden doğrula",
        "denetim",
        "denetle",
        "rapor",
        "raporla",
        "checksum",
        "checksums",
        "saglama",
        "sağlama",
    ),
    "de": (
        "uberprufen",
        "prufen",
        "validieren",
        "kontrollieren",
        "testen",
        "uberprufung",
        "prufung",
        "validierung",
        "integritat",
        "lint",
        "smoke",
        "test",
    ),
    "fr": (
        "verifier",
        "valider",
        "confirmer",
        "controler",
        "tester",
        "verification",
        "validation",
        "integrite",
        "lint",
        "smoke",
        "test",
    ),
}

SIGNAL_OUTPUT_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "en": (
        "output",
        "emit",
        "print",
        "report",
        "write out",
    ),
    "tr": (
        "output",
        "ckti",
        "cikti",
        "çıktı",
        "çıktısını",
        "yaz",
        "yazdir",
        "yazdır",
        "yazdirmasi",
        "yazdırması",
        "emit",
        "print",
    ),
    "de": (
        "ausgabe",
        "ausgeben",
        "emit",
        "print",
        "bericht",
    ),
    "fr": (
        "sortie",
        "output",
        "emit",
        "print",
        "rapport",
    ),
}

# ═══════════════════════════════════════════════════════════════════════
# 3. Prompt Template Registry (per-language, per-scenario)
# ═══════════════════════════════════════════════════════════════════════

FOLLOWUP_PROMPT_TEMPLATES: Dict[str, Dict[str, str]] = {
    "en": {
        "stale_duplicate_retry": (
            "Previous turn redundantly repeated and skipped: {files}. "
            "Do NOT rewrite them. Proceed directly to the next incomplete task."
        ),
        "recoverable_no_op_turn": (
            "Previous turn attempted a no-op update because target content already exists: {files}. "
            "Do NOT repeat the same change. If the related task is already satisfied, mark it complete and move on."
        ),
        "recoverable_search_replace_miss": (
            "Previous turn: SEARCH_REPLACE anchor not found in {files}. Do NOT stop. "
            "Do NOT search the same large block again. If needed, READ_FILE the target once, "
            "then use a short 1-5 line literal anchor for SEARCH_REPLACE.{hint} "
            "If the task is already satisfied, mark complete and proceed to the next missing task."
        ),
        "recoverable_read_result_echo": (
            "Previous turn produced only READ_FILE_RESULT output; no new <invoke> or <TASK_COMPLETED>. "
            "Do NOT echo the same result again. Use the read content, update the current task status, "
            "and proceed to the next incomplete task."
        ),
        "recoverable_terminal_result_echo": (
            "Previous turn produced only [TERMINAL_RESULT] output; no new <invoke> or <TASK_COMPLETED>. "
            "The system already injected [TERMINAL_RESULT]; do NOT echo or simulate it yourself. "
            "If this is a verification task, emit <TASK_COMPLETED> immediately since you have seen the result, then move to the next task. "
            "Otherwise, take the single required action using the available result. If an exact file path or generated report file is now known, use READ_FILE on that path instead of terminal Get-Content."
        ),
        "recoverable_terminal_wait_echo": (
            "Previous turn said it was waiting for terminal output but produced no new <invoke> or <TASK_COMPLETED>. "
            "If the terminal result has arrived, use it. If not, do NOT emit a waiting message; "
            "complete the verification task based on evidence, or run the single next required tool."
        ),
        "recoverable_sandbox_result_echo": (
            "Previous turn executed PYTHON_SANDBOX and the result is now in chat history. "
            "Do NOT run the same script again. Use the sandbox result to proceed: "
            "if the task is complete, emit <TASK_COMPLETED> immediately. "
            "If the result reveals issues that need fixing, emit the appropriate fix tool "
            "(SEARCH_REPLACE, WRITE_FILE, or BATCH_SEARCH_REPLACE) in the SAME response, then <TASK_COMPLETED>."
        ),
        "accepted_no_change": (
            "The file that was attempted to be rewritten in the previous turn was accepted as unchanged. "
            "Now proceed directly to the next incomplete task."
        ),
        "blocked_final_verification": (
            "Your previous <ALL_TASKS_COMPLETED> was blocked because the final verification task still needs its explicit <TASK_COMPLETED> tag. "
            "You already wrote the verification results in your response — you do NOT need to re-verify or re-read the same files. "
            "The only missing step is the tag itself. "
            "First emit <TASK_COMPLETED index=\"{index}\">{task}</TASK_COMPLETED>. "
            "Then, if no incomplete tasks remain, emit <ALL_TASKS_COMPLETED></ALL_TASKS_COMPLETED>."
        ),
        "default_continue": (
            "Continue with the remaining incomplete tasks. "
            "If multiple simple tasks remain (e.g. TERMINAL listings or READ_FILE verifications), "
            "combine them into a SINGLE response batch. "
            "Emit <TASK_COMPLETED> for each finished task before moving on."
        ),
    },
    "tr": {
        "stale_duplicate_retry": (
            "Onceki turda su dosya(lar) gereksiz tekrar edildi ve atlandi: {files}. "
            "Bunlari tekrar yazma; dogrudan siradaki eksik gorevi uygula."
        ),
        "recoverable_no_op_turn": (
            "Onceki turda su dosya(lar) icin no-op bir guncelleme denendi cunku hedef icerik zaten mevcut: {files}. "
            "Ayni degisikligi tekrar etme. Eger ilgili gorev zaten karsilandiysa bunu tamamlandi say ve dogrudan siradaki eksik gorevi uygula."
        ),
        "recoverable_search_replace_miss": (
            "Onceki turda su dosya(lar) SEARCH_REPLACE for anchor'i bulunamadi: {files}. Bu yuzden durma. "
            "Ayni buyuk blogu tekrar arama. Gerekirse yalniz hedef dosyayi bir kez READ_FILE ile ac; "
            "sonra okunan satirlardan birebir kopyalanmis 1-5 satirlik kisa bir anchor ile SEARCH_REPLACE yap.{hint} "
            "Gorev zaten karsilandiysa tamamlandi say ve dogrudan siradaki eksik gorevi uygula."
        ),
        "recoverable_read_result_echo": (
            "Onceki turda yalnizca READ_FILE_RESULT ciktisi uretildi; yeni <invoke> veya <TASK_COMPLETED> yoktu. "
            "Ayni sonucu tekrar etme. Okunan icerikleri kullan, mevcut task # durumunu guncelle ve bir sonraki eksik goreve gec."
        ),
        "recoverable_terminal_result_echo": (
            "Onceki turda yalnizca [TERMINAL_RESULT] ciktisi uretildi; yeni <invoke> veya <TASK_COMPLETED> yoktu. "
            "Sistem zaten [TERMINAL_RESULT] inject etti; kendin echo veya simule etme. "
            "Eger bu bir dogrulama (verification) task'i ise sonucu gordugune gore hemen <TASK_COMPLETED> emit et "
            "ve bir sonraki eksik goreve gec. Degilse, eldeki sonucu kullanarak gerekli tek aksiyonu al. Exact bir dosya yolu veya uretilmis rapor dosyasi artik biliniyorsa terminal Get-Content yerine o path icin READ_FILE kullan."
        ),
        "recoverable_terminal_wait_echo": (
            "Onceki tur terminal ciktiisini bekledigini soyledi ama yeni <invoke> veya <TASK_COMPLETED> uretmedi. "
            "Terminal sonucu geldiyse onu kullan; gelmediyse bekleme mesaji yazma, dogrulama task'ini sonuc kanitina gore tamamla "
            "veya gerekli tek sonraki araci calistir."
        ),
        "recoverable_sandbox_result_echo": (
            "Onceki turda PYTHON_SANDBOX calistirildi ve sonuc chat history'de mevcut. "
            "Ayni script'i tekrar calistirma. Sandbox sonucunu kullanarak devam et: "
            "gorev tamamsa hemen <TASK_COMPLETED> emit et. "
            "Sonucta duzeltilmesi gereken sorunlar varsa ayni response'da uygun fix tool'unu "
            "(SEARCH_REPLACE, WRITE_FILE veya BATCH_SEARCH_REPLACE) emit et, ardindan <TASK_COMPLETED>."
        ),
        "accepted_no_change": (
            "Onceki turda yeniden yazilmaya calisilan mevcut dosya tamamlandi sayildi. Simdi dogrudan siradaki eksik gorevi uygula."
        ),
        "blocked_final_verification": (
            "Önceki <ALL_TASKS_COMPLETED> etiketin reddedildi çünkü son verification görevi hala explicit <TASK_COMPLETED> tag'i bekliyor. "
            "Sen zaten verification sonuçlarını yanıtında yazdın — aynı dosyaları tekrar doğrulamana veya yeniden okumana gerek yok. "
            "Eksik olan sadece etiketin kendisi. "
            "Önce <TASK_COMPLETED index=\"{index}\">{task}</TASK_COMPLETED> emit et. "
            "Sonra eksik görev kalmadıysa <ALL_TASKS_COMPLETED></ALL_TASKS_COMPLETED> emit et."
        ),
        "default_continue": (
            "Kalan tamamlanmamis gorevleri yurutmeye devam et. "
            "Birden fazla basit gorev kaldiysa (ornegin TERMINAL listeleme veya READ_FILE dogrulamalari), "
            "bunlari TEK bir yanıt batch'inde birlestir. "
            "Her biten gorev icin sonraki adima gecmeden once <TASK_COMPLETED> emit et."
        ),
    },
    "de": {
        "stale_duplicate_retry": (
            "Vorheriger Zug hat redundant wiederholt und ubersprungen: {files}. "
            "Schreibe sie NICHT erneut. Fahre direkt mit der nachsten unvollstandigen Aufgabe fort."
        ),
        "recoverable_no_op_turn": (
            "Vorheriger Zug hat einen No-Op-Update versucht, weil der Zielinhalt bereits existiert: {files}. "
            "Wiederhole NICHT dieselbe Anderung. Wenn die zugehorige Aufgabe bereits erfullt ist, markiere sie als abgeschlossen und fahre fort."
        ),
        "recoverable_search_replace_miss": (
            "Vorheriger Zug: SEARCH_REPLACE-Anker nicht gefunden in {files}. Hore NICHT auf. "
            "Suche NICHT denselben grossen Block erneut. Falls notig, lies das Ziel einmal mit READ_FILE, "
            "dann verwende einen kurzen 1-5 Zeilen literalen Anker fur SEARCH_REPLACE.{hint} "
            "Wenn die Aufgabe bereits erfullt ist, markiere sie als abgeschlossen und fahre mit der nachsten fehlenden Aufgabe fort."
        ),
        "recoverable_read_result_echo": (
            "Vorheriger Zug hat nur READ_FILE_RESULT-Ausgabe produziert; kein neues <invoke> oder <TASK_COMPLETED>. "
            "Wiederhole NICHT dasselbe Ergebnis. Verwende den gelesenen Inhalt, aktualisiere den aktuellen Aufgabenstatus "
            "und fahre mit der nachsten unvollstandigen Aufgabe fort."
        ),
        "recoverable_terminal_result_echo": (
            "Vorheriger Zug hat nur [TERMINAL_RESULT]-Ausgabe produziert; kein neues <invoke> oder <TASK_COMPLETED>. "
            "Das System hat [TERMINAL_RESULT] bereits eingefugt; wiederhole oder simuliere es NICHT selbst. "
            "Wenn dies eine Verifikationsaufgabe ist, "
            "emitiere <TASK_COMPLETED> sofort, da du das Ergebnis gesehen hast, dann fahre mit der nachsten Aufgabe fort. "
            "Andernfalls nimm die einzelne erforderliche Aktion mit dem verfugbaren Ergebnis vor. Wenn nun ein exakter Dateipfad oder eine erzeugte Berichtdatei bekannt ist, verwende READ_FILE fur diesen Pfad statt terminal Get-Content."
        ),
        "recoverable_terminal_wait_echo": (
            "Vorheriger Zug sagte, er wartet auf Terminal-Ausgabe, produzierte aber kein neues <invoke> oder <TASK_COMPLETED>. "
            "Wenn das Terminal-Ergebnis angekommen ist, verwende es. Wenn nicht, sende KEINE Warte-Nachricht; "
            "schliesse die Verifikationsaufgabe auf Basis von Beweisen ab oder fuhre das einzelne nachste erforderliche Tool aus."
        ),
        "recoverable_sandbox_result_echo": (
            "Vorheriger Zug hat PYTHON_SANDBOX ausgefuhrt und das Ergebnis befindet sich jetzt im Chat-Verlauf. "
            "Fuhre NICHT dasselbe Skript erneut aus. Verwende das Sandbox-Ergebnis, um fortzufahren: "
            "wenn die Aufgabe abgeschlossen ist, emitiere sofort <TASK_COMPLETED>. "
            "Wenn das Ergebnis Probleme aufzeigt, die behoben werden mussen, emitiere das entsprechende Fix-Tool "
            "(SEARCH_REPLACE, WRITE_FILE oder BATCH_SEARCH_REPLACE) in der SELBEN Antwort, dann <TASK_COMPLETED>."
        ),
        "accepted_no_change": (
            "Die Datei, die im vorherigen Zug neu geschrieben werden sollte, wurde als unverandert akzeptiert. "
            "Fahre jetzt direkt mit der nachsten unvollstandigen Aufgabe fort."
        ),
        "blocked_final_verification": (
            "Dein vorheriges <ALL_TASKS_COMPLETED> wurde blockiert, weil die letzte Verifikationsaufgabe noch ihren expliziten <TASK_COMPLETED>-Tag benötigt. "
            "Du hast die Verifikationsergebnisse bereits in deiner Antwort geschrieben — du musst dieselben Dateien NICHT erneut verifizieren oder lesen. "
            "Der einzige fehlende Schritt ist der Tag selbst. "
            "Emitiere zuerst <TASK_COMPLETED index=\"{index}\">{task}</TASK_COMPLETED>. "
            "Wenn danach keine unvollständigen Aufgaben mehr übrig sind, emitiere <ALL_TASKS_COMPLETED></ALL_TASKS_COMPLETED>."
        ),
        "default_continue": (
            "Fahre mit den verbleibenden unvollstandigen Aufgaben fort. "
            "Wenn mehrere einfache Aufgaben verbleiben (z.B. TERMINAL-Auflistungen oder READ_FILE-Verifikationen), "
            "kombiniere sie in EINER einzigen Antwort-Batch. "
            "Emitiere <TASK_COMPLETED> fur jede erledigte Aufgabe, bevor du fortfahrst."
        ),
    },
    "fr": {
        "stale_duplicate_retry": (
            "Le tour precedent a redondamment repete et saute: {files}. "
            "Ne les recris PAS. Passe directement a la prochaine tache incomplete."
        ),
        "recoverable_no_op_turn": (
            "Le tour precedent a tente une mise a jour no-op car le contenu cible existe deja: {files}. "
            "Ne repete PAS le meme changement. Si la tache correspondante est deja satisfaite, marque-la comme terminee et continue."
        ),
        "recoverable_search_replace_miss": (
            "Tour precedent: ancre SEARCH_REPLACE introuvable dans {files}. Ne t'arrete PAS. "
            "Ne recherche PAS le meme grand bloc a nouveau. Si necessaire, lis la cible une fois avec READ_FILE, "
            "puis utilise une courte ancre litterale de 1-5 lignes pour SEARCH_REPLACE.{hint} "
            "Si la tache est deja satisfaite, marque-la comme terminee et passe a la prochaine tache manquante."
        ),
        "recoverable_read_result_echo": (
            "Le tour precedent n'a produit que la sortie READ_FILE_RESULT; pas de nouveau <invoke> ou <TASK_COMPLETED>. "
            "Ne repete PAS le meme resultat. Utilise le contenu lu, met a jour le statut de la tache actuelle "
            "et passe a la prochaine tache incomplete."
        ),
        "recoverable_terminal_result_echo": (
            "Le tour precedent n'a produit que la sortie [TERMINAL_RESULT]; pas de nouveau <invoke> ou <TASK_COMPLETED>. "
            "Le systeme a deja injecte [TERMINAL_RESULT]; ne le repete PAS et ne le simule PAS toi-meme. "
            "Si c'est une tache de verification, "
            "emet <TASK_COMPLETED> immediatement puisque tu as vu le resultat, puis passe a la prochaine tache. "
            "Sinon, effectue l'unique action requise en utilisant le resultat disponible. Si un chemin de fichier exact ou un fichier de rapport genere est maintenant connu, utilise READ_FILE sur ce chemin au lieu de terminal Get-Content."
        ),
        "recoverable_terminal_wait_echo": (
            "Le tour precedent a dit qu'il attendait la sortie du terminal mais n'a produit aucun nouveau <invoke> ou <TASK_COMPLETED>. "
            "Si le resultat du terminal est arrive, utilise-le. Sinon, n'emet PAS de message d'attente; "
            "termine la tache de verification sur la base des preuves, ou execute l'unique prochain outil requis."
        ),
        "recoverable_sandbox_result_echo": (
            "Le tour precedent a execute PYTHON_SANDBOX et le resultat est maintenant dans l'historique du chat. "
            "N'execute PAS le meme script a nouveau. Utilise le resultat du sandbox pour continuer: "
            "si la tache est terminee, emets <TASK_COMPLETED> immediatement. "
            "Si le resultat revele des problemes a corriger, emets l'outil de correction approprie "
            "(SEARCH_REPLACE, WRITE_FILE ou BATCH_SEARCH_REPLACE) dans la MEME reponse, puis <TASK_COMPLETED>."
        ),
        "accepted_no_change": (
            "Le fichier qui devait etre reecrit au tour precedent a ete accepte comme inchange. "
            "Passe maintenant directement a la prochaine tache incomplete."
        ),
        "blocked_final_verification": (
            "Votre <ALL_TASKS_COMPLETED> précédent a été bloqué parce que la dernière tâche de vérification a encore besoin de son tag <TASK_COMPLETED> explicite. "
            "Vous avez déjà écrit les résultats de vérification dans votre réponse — vous n'avez PAS besoin de revérifier ou de relire les mêmes fichiers. "
            "La seule étape manquante est le tag lui-même. "
            "Émets d'abord <TASK_COMPLETED index=\"{index}\">{task}</TASK_COMPLETED>. "
            "Ensuite, s'il ne reste plus de tâches incomplètes, émets <ALL_TASKS_COMPLETED></ALL_TASKS_COMPLETED>."
        ),
        "default_continue": (
            "Continue avec les taches inachevees restantes. "
            "S'il reste plusieurs taches simples (par exemple listes TERMINAL ou verifications READ_FILE), "
            "combine-les en UN SEUL lot de reponse. "
            "Emet <TASK_COMPLETED> pour chaque tache terminee avant de continuer."
        ),
    },
}

# ═══════════════════════════════════════════════════════════════════════
# 4. Language Detection (lightweight, dependency-free)
# ═══════════════════════════════════════════════════════════════════════

# Unicode character ranges used as strong language hints
_TURKISH_CHARS = re.compile(r'[çğıöşüÇĞİÖŞÜ]')
_GERMAN_CHARS = re.compile(r'[äöüßÄÖÜ]')
_FRENCH_CHARS = re.compile(r'[éèàçâêîôûÉÈÀÇÂÊÎÔÛ]')

# Common English words that strongly suggest English text
_ENGLISH_HINT_WORDS = (
    "the", "and", "show", "create", "verify", "update", "check",
    "run", "execute", "display", "print", "validate", "confirm",
    "read", "file", "content", "test", "write", "new", "generate",
)

# Folded-ASCII Turkish keywords that strongly suggest TR
# (used after Turkish-char stripping in _build_task_followup_prompt etc.)
_TURKISH_HINT_WORDS = (
    "oku", "goster", "dogrula", "dogrulama", "kontrol", "incele", "analiz",
    "guncelle", "degistir", "duzelt", "ekle", "kaldir", "olustur", "yaz",
    "calistir", "icerik", "icerigini", "dosya", "klasor", "gorev",
)

# Folded-ASCII German keywords that strongly suggest DE
_GERMAN_HINT_WORDS = (
    "anzeigen", "zeigen", "lesen", "inhalt", "uberprufen", "prufen",
    "kontrollieren", "validieren", "testen", "erstellen", "schreiben",
    "ausfuhren", "befehl", "aktualisieren", "andern", "ersetzen",
)

# Folded-ASCII French keywords that strongly suggest FR
_FRENCH_HINT_WORDS = (
    "afficher", "montrer", "lire", "contenu", "verifier", "controler",
    "tester", "creer", "ecrire", "executer", "commande", "modifier",
    "changer", "remplacer", "corriger", "ajouter", "supprimer",
)

# Minimum hint count thresholds
_ENGLISH_HINT_THRESHOLD = 2
_TURKISH_HINT_THRESHOLD = 1
_GERMAN_HINT_THRESHOLD = 1
_FRENCH_HINT_THRESHOLD = 1


def detect_task_language(task_text: str) -> str:
    """Return ISO-639-1 language code for a task description.

    Fast, dependency-free heuristic (no NLP libraries):
      1. Unicode character hints (strongest signal)            -> "tr"/"de"/"fr"
      2. Keyword-overlap across all TASK_KEYWORD languages       -> best match
      3. Folded-ASCII hint words (legacy fallback)             -> "tr"/"de"/"fr"/"en"
      4. Default fallback                                      -> "en"

    Keyword-overlap is checked first so that folded-ASCII Turkish
    (e.g. icerigini) or German/French ASCII-only task texts are
    correctly identified even without native characters.
    """
    text = str(task_text or "").strip()
    if not text:
        return "en"

    folded = text.translate(str.maketrans({
        'ç': 'c', 'Ç': 'c',
        'ğ': 'g', 'Ğ': 'g',
        'ı': 'i', 'İ': 'i',
        'ö': 'o', 'Ö': 'o',
        'ş': 's', 'Ş': 's',
        'ü': 'u', 'Ü': 'u',
    })).lower()

    # Phase 0: Unicode character hints (strongest signal).
    # Give a bonus to the matching language so a tiny EN overlap
    # (e.g. "test" in an otherwise Turkish sentence) cannot overrule it.
    unicode_bonus: dict[str, int] = {}
    if _TURKISH_CHARS.search(text):
        unicode_bonus["tr"] = 2
    if _GERMAN_CHARS.search(text):
        unicode_bonus["de"] = 2
    if _FRENCH_CHARS.search(text):
        unicode_bonus["fr"] = 2

    # Phase 1: keyword-overlap detection across all TASK_KEYWORDS languages
    # Use compiled word-boundary regex (same as task_text_matches_category)
    # to avoid substring false-positives (e.g. EN "test" matching "test etmek")
    lang_scores: dict[str, int] = {}
    for lang_code, categories in TASK_KEYWORDS.items():
        score = unicode_bonus.get(lang_code, 0)
        for category in categories:
            regex = _compile_category_regex(lang_code, category)
            score += len(regex.findall(folded))
        lang_scores[lang_code] = score

    best_lang = max(lang_scores, key=lambda k: lang_scores[k])
    best_score = lang_scores[best_lang]
    if best_score > 0:
        runner_up = max((v for k, v in lang_scores.items() if k != best_lang), default=0)
        # Require a clear lead (2x runner-up or score >= 3) to avoid false positives
        if best_score >= 3 or best_score > runner_up:
            return best_lang

    # Phase 2: Unicode character fallback (if keyword overlap was inconclusive)
    if _TURKISH_CHARS.search(text):
        return "tr"
    if _GERMAN_CHARS.search(text):
        return "de"
    if _FRENCH_CHARS.search(text):
        return "fr"

    # Phase 3: folded-ASCII hint words (legacy fallback)
    tr_hint_count = sum(1 for word in _TURKISH_HINT_WORDS if word in folded)
    if tr_hint_count >= _TURKISH_HINT_THRESHOLD:
        return "tr"
    de_hint_count = sum(1 for word in _GERMAN_HINT_WORDS if word in folded)
    if de_hint_count >= _GERMAN_HINT_THRESHOLD:
        return "de"
    fr_hint_count = sum(1 for word in _FRENCH_HINT_WORDS if word in folded)
    if fr_hint_count >= _FRENCH_HINT_THRESHOLD:
        return "fr"
    en_hint_count = sum(1 for word in _ENGLISH_HINT_WORDS if word in folded)
    if en_hint_count >= _ENGLISH_HINT_THRESHOLD:
        return "en"

    # Default fallback
    return "en"


# ═══════════════════════════════════════════════════════════════════════
# 5. Compiled Regex Cache (performance)
# ═══════════════════════════════════════════════════════════════════════

_regex_cache: Dict[str, Pattern] = {}


def _ascii_fold(text: str) -> str:
    """Return ASCII-folded lowercase form for Turkish/German/French chars."""
    return str(text or "").translate(str.maketrans({
        'ç': 'c', 'Ç': 'c',
        'ğ': 'g', 'Ğ': 'g',
        'ı': 'i', 'İ': 'i',
        'ö': 'o', 'Ö': 'o',
        'ş': 's', 'Ş': 's',
        'ü': 'u', 'Ü': 'u',
    })).lower()


def _compile_category_regex(lang: str, category: str) -> Pattern:
    """Compile and cache a word-boundary regex for a keyword category.

    Falls back to English keywords if the requested language or category
    has no entries, ensuring the system never crashes on a miss.
    Keywords are ASCII-folded so they match folded text in word-boundary
    regexes (e.g. Turkish 'keşfet' matches 'kesfet').
    """
    cache_key = f"{lang}:{category}"
    if cache_key not in _regex_cache:
        keywords = TASK_KEYWORDS.get(lang, TASK_KEYWORDS["en"]).get(category, ())
        if not keywords:
            # Fallback to English if category empty for requested lang
            keywords = TASK_KEYWORDS["en"].get(category, ())
        # Fold keywords so Turkish chars align with folded input text.
        keywords = tuple(_ascii_fold(kw) for kw in keywords)
        escaped = [re.escape(kw) for kw in keywords]
        # Turkish (and other agglutinative languages) benefit from prefix-only
        # matching for terminal-wait keywords so conjugated forms like
        # "bekliyorum", "ciktiyi" are caught without listing every inflection.
        if lang == "tr" and category == "terminal_wait":
            pattern = r"\b(" + "|".join(escaped) + r")"
        else:
            pattern = r"\b(" + "|".join(escaped) + r")\b"
        _regex_cache[cache_key] = re.compile(pattern, re.IGNORECASE)
    return _regex_cache[cache_key]


# ═══════════════════════════════════════════════════════════════════════
# 6. Public API
# ═══════════════════════════════════════════════════════════════════════

_SUB_CATEGORY_REGEX_CACHE: Dict[Tuple[str, str], Pattern] = {}

_MODIFY_SUB_VERBS: Dict[str, Tuple[str, ...]] = {
    "en": (
        "update", "modify", "change", "replace", "fix", "add", "remove",
        "delete", "rename", "refactor", "edit", "patch", "correct", "inject",
    ),
    "tr": (
        "guncelle", "degistir", "duzelt", "ekle", "kaldir", "sil",
        "yeniden adlandir", "duzenle", "yama", "cikar", "inject",
    ),
    "de": (
        "aktualisieren", "andern", "ersetzen", "reparieren", "korrigieren",
        "hinzufugen", "entfernen", "loschen", "umbenennen", "bearbeiten",
        "patchen", "korrigieren", "injizieren",
    ),
    "fr": (
        "mettre a jour", "modifier", "changer", "remplacer", "reparer",
        "ajouter", "supprimer", "effacer", "renommer", "refactoriser",
        "editer", "corriger", "injecter",
    ),
}

_ANALYZE_SUB_VERBS: Dict[str, Tuple[str, ...]] = {
    "en": ("detect", "analyze", "analyse", "investigate", "assess", "explore", "discover"),
    "tr": ("tespit et", "analiz et", "incele", "degerlendir", "kesfet", "arastir"),
    "de": ("erkennen", "analysieren", "untersuchen", "bewerten", "erforschen", "entdecken"),
    "fr": ("detecter", "analyser", "examiner", "evaluer", "explorer", "decouvrir"),
}


def _compile_sub_category_regex(lang: str, sub_category: str) -> Pattern:
    cache_key = (lang, sub_category)
    if cache_key not in _SUB_CATEGORY_REGEX_CACHE:
        if sub_category == "modify":
            verbs = _MODIFY_SUB_VERBS.get(lang, _MODIFY_SUB_VERBS["en"])
        elif sub_category == "analyze":
            verbs = _ANALYZE_SUB_VERBS.get(lang, _ANALYZE_SUB_VERBS["en"])
        else:
            verbs = ()
        folded_verbs = tuple(_ascii_fold(v) for v in verbs)
        escaped = [re.escape(v) for v in folded_verbs]
        pattern = r"\b(" + "|".join(escaped) + r")\b"
        _SUB_CATEGORY_REGEX_CACHE[cache_key] = re.compile(pattern, re.IGNORECASE)
    return _SUB_CATEGORY_REGEX_CACHE[cache_key]


def task_text_is_compound_action(
    text: str, action_categories: Tuple[str, ...] = ("create", "edit", "verify", "read")
) -> bool:
    """Return True if *text* matches keywords from multiple action categories.

    Compound tasks (e.g. "detect corruption, create impact_report.json") mix
    create, edit, verify, or read semantics. They should not be auto-completed
    from a single file write because one sub-action does not imply the whole
    task is done.

    Also detects mixed sub-actions within the edit category (e.g. "detect and
    fix corruption" or "inject, detect, report, fix" mix analysis with
    modification).
    """
    try:
        folded = text.translate(str.maketrans({
            'ç': 'c', 'Ç': 'c', 'ğ': 'g', 'Ğ': 'g', 'ı': 'i', 'İ': 'i',
            'ö': 'o', 'Ö': 'o', 'ş': 's', 'Ş': 's', 'ü': 'u', 'Ü': 'u',
        })).lower()
        lang = detect_task_language(folded)
        matched = [
            cat for cat in action_categories
            if task_text_matches_category(folded, lang, cat)
        ]
        if len(matched) >= 2:
            return True

        # Within a single category (usually edit), mixed analysis vs
        # modification verbs also indicate a compound task.
        folded_ascii = _ascii_fold(folded)
        has_modify = bool(
            _compile_sub_category_regex(lang, "modify").search(folded_ascii)
        )
        has_analyze = bool(
            _compile_sub_category_regex(lang, "analyze").search(folded_ascii)
        )
        return has_modify and has_analyze
    except Exception:
        return False


def get_task_keywords(lang: str) -> Dict[str, Tuple[str, ...]]:
    """Return all keyword tuples for a language (fallback EN)."""
    return TASK_KEYWORDS.get(lang, TASK_KEYWORDS["en"])


def task_text_matches_category(text: str, lang: str, category: str) -> bool:
    """Check if *text* contains any keyword from *category* for *lang*.

    Uses a cached compiled word-boundary regex for speed.
    Falls back to English keywords if the language/category is missing.
    Input text is ASCII-folded so Turkish/German/French keywords align.
    """
    regex = _compile_category_regex(lang, category)
    folded = _ascii_fold(text)
    return bool(regex.search(folded))


def get_verification_keywords(lang: str) -> Tuple[str, ...]:
    """Return verification keyword tuple for a language (fallback EN)."""
    return VERIFICATION_KEYWORDS.get(lang, VERIFICATION_KEYWORDS["en"])


def get_signal_output_keywords(lang: str) -> Tuple[str, ...]:
    """Return signal-output keyword tuple for a language (fallback EN)."""
    return SIGNAL_OUTPUT_KEYWORDS.get(lang, SIGNAL_OUTPUT_KEYWORDS["en"])


def get_followup_template(lang: str, template_id: str) -> str:
    """Return a localized follow-up prompt template (fallback EN).

    Args:
        lang: ISO-639-1 language code.
        template_id: One of the keys in FOLLOWUP_PROMPT_TEMPLATES.

    Returns:
        The localized template string, or the EN fallback if the
        language or template_id is not found. Returns empty string
        if the template_id does not exist in any language.
    """
    lang_map = FOLLOWUP_PROMPT_TEMPLATES.get(lang, FOLLOWUP_PROMPT_TEMPLATES["en"])
    return lang_map.get(template_id, FOLLOWUP_PROMPT_TEMPLATES["en"].get(template_id, ""))


def resolve_language(task_text: str, settings_override: str = "auto") -> str:
    """Resolve the effective language for a task.

    If *settings_override* is a concrete language code (not "auto"),
    it takes precedence. Otherwise, auto-detect from *task_text*.

    Args:
        task_text: The task description to analyse.
        settings_override: User-configured language preference, or "auto".

    Returns:
        ISO-639-1 language code (e.g. "en", "tr", "de", "fr").
    """
    if settings_override and settings_override != "auto":
        return settings_override
    return detect_task_language(task_text)
