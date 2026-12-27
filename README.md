<div align="center">

<img src="clawd_pet/web/icon-192.png" width="92" alt="Clawd">

# Clawd Quota Pet

**Claude, Codex ve Antigravity kotalarını masaüstünden takip et.**

[![Sürüm 0.2.0](docs/images/version.svg)](https://github.com/The1545/clawd-quota-pet/releases/tag/v0.2.0)
[![Testler](https://github.com/The1545/clawd-quota-pet/actions/workflows/tests.yml/badge.svg)](https://github.com/The1545/clawd-quota-pet/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-9894df)](#kurulum)
[![PySide6 6.8+](https://img.shields.io/badge/PySide6-6.8%2B-68d9c1)](pyproject.toml)
[![Windows x64](https://img.shields.io/badge/Windows-x64-73b7f4)](docs/windows.md)
[![KDE Plasma](https://img.shields.io/badge/KDE-Plasma-f4ac77)](#linux--bazzite-kde-plasma-ve-xwayland)
[![Mobil PWA](https://img.shields.io/badge/Mobil-PWA-9894df)](docs/telefon.md)

[**Son sürümü indir**](https://github.com/The1545/clawd-quota-pet/releases/latest) · [Kurulum](#kurulum) · [Telefondan takip](docs/telefon.md) · [Kılavuz](docs/kilavuz.md)

<img src="docs/images/clawd-wide-v27.png" width="100%" alt="Geniş web panelinde gün batımı, dinlenen Clawd ve üç hizmetin kota kartları">

<sub>Geniş web görünümü · Ekran görüntülerinde örnek veriler kullanıldı.</sub>

</div>

Clawd’a tıkladığında her hizmetin kalan kotasını, yenilenmesine ne kadar kaldığını ve yerel sıfırlanma saatini görürsün. Bir araç soru sorduğunda veya izin beklediğinde Clawd elini kaldırır. KDE’de baloncuktaki **Aç** düğmesi seni ilgili uygulamaya götürür.

<p align="center">
  <img src="docs/images/clawd-desktop-v28.png" width="32%" alt="Masaüstünde kalan limitler ve aktif Codex kartı">
  &nbsp;
  <img src="docs/images/clawd-settings-v28.png" width="32%" alt="Telefon eşleştirme, boyut ve sabitleme ayarları">
  &nbsp;
  <img src="docs/images/clawd-dashboard-v27.png" width="26%" alt="Telefondan canlı kota takibi">
</p>

### Kota kartlarını okuma

İki dönem varsa solda beş saatlik, sağda haftalık **kalan** kota görünür. Örneğin solda **%32** yazıyorsa kısa dönem kotanın yaklaşık üçte biri kalmıştır. Çubuk %40 ve altında turuncuya, %15 ve altında mercan rengine döner. Soluk değer eski bir ölçümü, `—` ise doğrulanamayan bir değeri gösterir.

<div align="center">

| <img src="clawd_pet/assets/myclawd/writing.gif" width="174" alt="Kod yazan Clawd"> | <img src="clawd_pet/assets/myclawd/testing.gif" width="174" alt="Test yapan Clawd"> | <img src="clawd_pet/assets/myclawd/permission.gif" width="174" alt="El kaldıran Clawd"> | <img src="clawd_pet/assets/myclawd/done.gif" width="174" alt="İşi tamamlayan Clawd"> |
| :---: | :---: | :---: | :---: |
| Kod yazıyor | Test ediyor | İzin bekliyor | İş bitti |

</div>

[Tüm animasyonları incele →](clawd_pet/assets/myclawd/)

## Kurulum

### Windows 10 ve 11 · x64

1. [Windows ZIP paketini indir](https://github.com/The1545/clawd-quota-pet/releases/download/v0.2.0/ClawdQuotaPet-0.2.0-windows-x64.zip).
2. **Tümünü ayıkla** ile içeriği kalıcı bir klasöre çıkar. `_internal` klasörünü uygulamanın yanında tut.
3. **ClawdQuotaPet.exe** dosyasını aç. Python pakete dahildir. Kullanacağın hizmetlerin istemcilerini ayrıca kurup oturum aç.

[Windows’ta hesaplar, bildirimler ve kaldırma](docs/windows.md)

### Linux · Bazzite, KDE Plasma ve XWayland

Python 3.11 veya üzeri, `venv` ve `pip` gerekir. [Sürüm paketini](https://github.com/The1545/clawd-quota-pet/releases/latest) açıp proje klasöründe aşağıdaki komutları çalıştır. Git kullanıyorsan önce depoyu klonlayabilirsin.

```bash
git clone https://github.com/The1545/clawd-quota-pet.git
cd clawd-quota-pet
```

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
./run.sh
```

İlk çalıştırmada Clawd, desteklenen yerel istemciler için olay bağlantılarını ayarlar. Çalışırken bu uygulamaların KDE açılır bildirimlerini kendi baloncuklarında gösterir. Normal çıkışta önceki bildirim ayarlarını geri yükler. [Hangi ayarlar değişiyor?](docs/kilavuz.md#sorular-izinler-ve-mini-bildirimler)

### Hesapları bağlama

API anahtarı girmen gerekmez. Takip etmek istediğin hizmetin yerel istemcisinde oturum aç veya karttaki **Giriş yap** düğmesini kullan.

| Hizmet | Yerel istemci | Olağan kontrol aralığı |
| --- | --- | --- |
| Claude | Claude Code CLI | 10 dakika |
| Codex | Codex CLI ve ChatGPT oturumu | 5 dakika |
| Antigravity | Windows’ta `agy`, Linux’ta uygulama veya `agy` | 5 dakika |

Codex’in soru ve izin bildirimleri için **Ayarlar → Hooks** bölümünde Clawd bağlantılarını inceleyip etkinleştir. [Hesaplar ve kota kaynakları](docs/kilavuz.md#hesap-bağlantıları)

### Masaüstü kısayolları

| Hareket | Sonuç |
| --- | --- |
| Sol tık | Kota panelini açar veya kapatır. |
| Sağ tık | Boyut, sabitleme, başlangıç ve telefon ayarlarını açar. |
| Sürükleme | Sabitleme kapalıysa Clawd’ı taşır. |
| `Esc` | Ayarlardan panel görünümüne döner veya paneli kapatır. |

Linux’ta uygulama menüsüne eklemek için kaynak klasörünü kalıcı bir konuma yerleştir ve sanal ortam etkinken `python -m clawd_pet.install` çalıştır. [Kaldırma](docs/kilavuz.md#kaldırma)

## Telefondan takip

Mobil panel masaüstündeki ölçümleri gösterir. Kendi HTTPS alan adını yapılandırıp bilgisayardan eşleştirmeyi onayladıktan sonra telefondan canlı durumu izleyebilir ve yenileme isteyebilirsin.

**[Telefon kurulumunu aç →](docs/telefon.md)**

---

[Kullanım ve gizlilik](docs/kilavuz.md) · [Görsel kaynakları ve kullanım koşulları](ATTRIBUTION.md) · [Sorun bildir](https://github.com/The1545/clawd-quota-pet/issues)

Bu proje ticari olmayan kullanım için hazırlanmıştır. Anthropic, OpenAI veya Google’ın resmî ürünü değildir.
