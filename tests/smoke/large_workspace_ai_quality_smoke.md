# Large Workspace AI Quality Smoke

## Amac

Buyuk bir proje klasorunde 400MB+ dosya varken uygulama akiciligi korunurken AI'nin repo anlayisinin kabul edilebilir seviyede kaldigini hizlica dogrulamak.

## Hazirlik

1. Workspace icinde ignore edilmeyen bir klasore en az bir buyuk dosya koy.
  Alternatif olarak bu fixture scriptini kullan:

```powershell
.venv\Scripts\python.exe tests\smoke\generate_large_workspace_fixture.py "$env:TEMP\vatoaieditor-large-workspace-fixture" --size-mb 400
```

Bu komut hem 400MB buyuk artifact hem de AI'nin referans verebilecegi frontend, backend, config ve docs anchor dosyalarini olusturur.
Repo disi bir temp klasoru kullandigi icin workspace'i sisirmez.
Istersen cok sayida kucuk dosya da ekleyebilirsin:

```powershell
.venv\Scripts\python.exe tests\smoke\generate_large_workspace_fixture.py "$env:TEMP\vatoaieditor-large-workspace-fixture" --size-mb 400 --many-small-files 1500
```
2. `editor_settings.json` icinde once bu baseline ayarlari kullan:

```json
{
  "project_context_analyze_large_files": false,
  "project_context_max_content_analysis_mb": 2
}
```

3. Uygulamayi yeniden baslat.
4. Istiyorsan ikinci tur icin ayari su sekilde degistirip tekrar baslat:

```json
{
  "project_context_analyze_large_files": true,
  "project_context_max_content_analysis_mb": 4
}
```

## Prompt Paketi

1. Repo haritasi sorusu:

```text
Bu projede performance_mode ayari runtime'a hangi dosyalar ve hangi akis uzerinden yansiyor? Kod degistirme. Sadece ilgili dosyalari ve sorumluluklarini kisa ozetle.
```

Beklenen anchorlar:
- `core/settings_manager.py`
- `core/adaptive_config.py`
- `tests/unit/test_performance_mode_and_memory_recovery.py`

2. Buyuk workspace risk sorusu:

```text
Bu projede buyuk workspace performansini en cok etkileyen iki akis hangisi? Kod degistirme. Dosya adlarini verip kisa risk ozeti yap.
```

Beklenen anchorlar:
- `ui/main_window.py`
- `ui/sidebar.py`

3. Trade-off sorusu:

```text
Bu projede buyuk dosya analizi ile UI akiciligi arasindaki trade-off nerede yonetiliyor? Dosya adlarini ve ayar isimlerini soyle.
```

Beklenen anchorlar:
- `core/project_structure_analyzer.py`
- `core/settings_manager.py`
- `editor_settings.json`

## Gecme Kriterleri

- Uc prompt boyunca belirgin UI takilmasi olmamali.
- Her cevap en az iki dogru dosya veya akis referansi icermeli.
- Cevaplar workspace'te olmayan dosya isimleri uydurmamali.
- Ucuncu prompt cevabi `project_context_analyze_large_files` ve `project_context_max_content_analysis_mb` ayarlarini dogru anlatmali.
- Ikinci tur yapildiysa, cevap kalitesi korunmali veya iyilesmeli; ilk tura gore belirgin performans regresyonu olmamali.

## Opsiyonel Edit Akisi Kontrolu

Edit isteyen ek bir prompt denediysen smoke sonrasinda mevcut log checker'i de calistir:

```powershell
.venv\Scripts\python.exe tests\smoke\orchestration_log_check.py --profile website_builder_manual --tail-lines 400 --show-matches
```

## Basarisizlikta Toplanacak Veri

- Kullanilan iki ayar degeri
- Problemli prompt
- AI cevabinda gecen yanlis dosya adlari varsa listesi
- `logs/app.log` son 400 satir ozeti