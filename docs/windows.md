# Windows 10 / 11 x64

[← Clawd Quota Pet](../README.md) · [Sürümü indir](https://github.com/The1545/clawd-quota-pet/releases/latest)

## Taşınabilir uygulama

Windows x64 ZIP dosyasını bir klasöre çıkar. `ClawdQuotaPet.exe` ve `_internal` birlikte kalmalı. Uygulamayı başlatıp Clawd’a tıkla. Sağ tıkla boyutu ayarlayabilir, yerini sabitleyebilir ve açılışta başlatmayı seçebilirsin. Bu tercih geçerli kullanıcının Windows başlangıç kaydını değiştirir.

## Hesaplar

Clawd’a API anahtarı girmen gerekmez. Kullanacağın istemcileri Windows’ta kendi kullanıcı hesabınla kur. İstemciyi sonradan kurduysan Clawd’ı kapatıp yeniden başlat.

- **Claude** yerel Claude Code girişini kullanır. Windows tarafında okunabilir bir Claude Code oturumu gerekir.
- **Codex** kota bilgisini `codex app-server` üzerinden alır. Giriş istendiğinde doğrulanmış ChatGPT veya OpenAI bağlantısı varsayılan tarayıcıda açılır.
- **Antigravity** kota için `agy usage --json` kullanır. Önce Antigravity CLI’da oturum aç. Masaüstü uygulaması standart konumdaysa giriş düğmesi uygulamayı açabilir.

PowerShell’de kurulu istemcileri `Get-Command claude, codex, agy` ile kontrol edebilirsin. Clawd, PATH üzerindeki EXE, CMD ve BAT dosyalarını, kullanıcı klasöründeki `.local\bin` ve `%APPDATA%\npm` dizinlerini arar. Yalnız WSL içinde kurulan istemciler bu sürümün kapsamı dışındadır.

## İsteğe bağlı bildirimler

Windows sürümü KDE bildirimlerini dinlemez. Soru ve izin olayları için kalıcı uygulama klasöründe PowerShell açıp aşağıdaki komutu çalıştır.

```powershell
.\ClawdQuotaPet.exe --install-hooks
```

Bu işlem kullanıcı klasöründeki `.claude\settings.json`, `.codex\hooks.json` ve `.gemini\config\hooks.json` dosyalarına Clawd komutlarını ekler. Mevcut yapılandırma ilk değişiklikte yedeklenir. Codex’te **Ayarlar → Hooks** bölümünde komutları inceleyip etkinleştir. Bildirimler yerel istemcinin gönderdiği olaylarla sınırlıdır. İlgili uygulamaya kendin geçerek onay verirsin.

## Telefonda görüntüleme

[Telefon kılavuzundaki](telefon.md) sunucu komutu yerine aşağıdaki komutu kendi HTTPS alan adınla çalıştır. Tünel ve eşleştirme adımları aynıdır.

```powershell
.\ClawdQuotaPet.exe --mobile --port 48761 --origin https://usage.example.com
```

## Güncelleme veya kaldırma

Başlangıç seçeneğini kapat ve uygulamadan çık. Olay bağlantılarını kurduysan klasörü taşımadan veya silmeden önce eski klasörde `.\ClawdQuotaPet.exe --remove-hooks` çalıştır. Ardından uygulama klasörünü kaldırabilirsin. Ayarlar ve eşleştirmeler `%LOCALAPPDATA%\clawd-quota-pet` altında korunur. Yeni klasörde istediğin özellikleri tekrar etkinleştir.

## Kaynaktan çalıştırma

Python 3.11 veya üzeri ile proje kökünde aşağıdaki komutları kullan.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe windows_launcher.py
```
