# Orchestration Smoke Notes

## Kapsanan replay akışı

- Build response ile placeholder içeren başlangıç dosyası yazımı
- Placeholder continuation prompt üretimi
- CSS placeholder doldurma sonrası kalan JS placeholder için repair mode'a geçiş
- Repair sonrasında placeholder kalmadığında continuation durması

## Kapsanan log regression akışı

- Placeholder continuation sırasında `READ_FILE` loop üretildiğinde execution-level block uygulanması
- Arka arkaya boş turlar sonrası Gap4 circuit-breaker'ın otomatik continuation'ı durdurması
- Placeholder'lar dururken `TASK_COMPLETED` ve `ALL_TASKS_COMPLETED` sinyallerinin ortak completion gate tarafından reddedilmesi
- TaskTracker `all_completed` callback'inin placeholder blocker varken finalize etmeyi reddetmesi
- JavaScript selector uyuşmazlığında WRITE_FILE validation block'unun tetiklenmesi ve Gap4 placeholder skip guard'ının devreye girmesi
- Truncation marker (`... [ara kısım kesildi] ...`) bulaşmasının atomic write cleanup aşamasında dosya içeriğinden temizlenmesi

## Ortak test altyapısı

- `tests/unit/orchestration_test_utils.py`
  - GUI açmadan `MainWindow` orchestration method'larını bound ederek replay harness üretir
- `tests/fixtures/orchestration_log_cases.py`
  - `app.log` kaynaklı historical incident fixture'larını tutar

## Çalıştırma

```bash
python -m unittest tests.unit.test_task_tracker tests.unit.test_input_sanitizer tests.unit.test_orchestration_flow tests.unit.test_orchestration_replay tests.unit.test_orchestration_log_regressions
```

## Discovery

```bash
python -m unittest discover -s tests -p "test*.py"
```

## Notlar

- Replay harness gerçek GUI açmadan `MainWindow` orkestrasyon metodlarını bound method olarak kullanır.
- `test_orchestration_replay.py` sentetik AI tool-call response'larını parse edip gerçek `_execute_atomic_file_operations` ve `_check_and_continue_for_placeholders` akışından geçirir.
- `test_orchestration_log_regressions.py` gerçek `logs/app.log` incident pattern'lerinden türetilmiş regression senaryolarını çalıştırır.
- Amaç model kalitesini değil, orkestrasyon guard/followup/completion davranışını doğrulamaktır.
