# Clawd Quota Pet

Bazzite / KDE Plasma / Wayland kullanan bu bilgisayar için Python + PySide6 ile hazırlanmış küçük masaüstü arkadaşı. Clawd’a tıklandığında Claude, Codex ve Antigravity aboneliklerinin **kalan** yüzdeleri ve sıfırlanma süreleri açılır.

## Geliştirici ve yapay zekâ desteği

Clawd Quota Pet’i [The1545](https://github.com/The1545), **Google Antigravity**, **OpenAI Codex** ve **Anthropic Claude** desteğiyle geliştirdi.

## Çalıştırma

Bu bilgisayarın sistem Python’unda PySide6 hazırdır:

```bash
./run.sh
```

Uygulama menüsüne eklemek için:

```bash
python3 -m clawd_pet.install
```

- Clawd’a tıkla: 340 piksel genişliğindeki sohbet baloncuğunu yumuşak açılma/kapanma animasyonuyla aç/kapat.
- Clawd’ı sürükleyerek taşıyabilirsin. Açık baloncuk Clawd’ı takip eder. Üstte yer kalmazsa altına açılır.
- **Yerini sabitle** açıkken Clawd yürümez ve sürüklenmez. Tıklama ve sağ tık çalışmaya devam eder.
- **Clawd boyutu** satırındaki eksi ve artı düğmeleri boyutu %100 ile %250 arasında 25 puan değiştirir. Yüzdeye basarak ilk boyuta dönebilirsin. Konum, boyut ve sabitleme tercihi kaydedilir.
- Clawd’a sağ tıklayarak veya paneldeki dişliye basarak **Ayarlar** bölümünü açabilirsin. Buradan telefonu eşleştirebilir, Clawd’ın yerini sabitleyebilir, açılışta başlatmayı ayarlayabilir veya uygulamadan çıkabilirsin.
- `Esc` ile ayarlardan limitlere dönersin. Limitler açıkken `Esc` paneli kapatır. Clawd’a tıklayarak tekrar açabilirsin; görev çubuğunda ve sistem tepsisinde simge oluşturulmaz.
- AI etkinliği algılandığında ilgili araç türüne göre MyClawd animasyonu oynar (`writing`, `reading`, `bash`, `git`, `git-commit`, `git-push`, `git-pr`, `search`, `web-fetch`, `browser`, `testing`, `build`, `deploy`, `database`, `debug`, `agent`, `tool-failure`). Birden fazla AI aynı anda çalışıyorsa en yüksek öncelikli etkinlik gösterilir (`permission` → `question` → `tool-failure` → `deploy` → `git-push` → `git-pr` → `git-commit` → `git` → `testing` → `build` → `debug` → `database` → `browser` → `agent` → `search` → `web-fetch` → `bash` → `writing` → `reading` → `thinking` → `done`).
- Son aktif oturum temiz bittiğinde kısa bir `done` animasyonu oynar, ardından saate göre dinlenme rutinine geçer (`00–06` gece kuşu, 3 dk sonra uyuklama; `22–24` gece kuşu, 6 dk; `06–12` kahve/kitap, 12 dk; `12–22` gündüz karışık, 12 dk). 25 saniye uyuklamadan sonra yere düşüp yatış (`collapse` → `lying-sleep`) moduna geçer.
- Soru veya izin beklenirken `ask` / `permission` animasyonu ve mini baloncuk görünür. Eşleştirme onayı açıkken de `permission` animasyonu oynar.
- Yalnızca masaüstünde gerçekten ilerlerken ayakları hareket eder; animasyon geçişleri gerçek `enter`/`exit` klipleriyle yapılır ve tek seferlik klipler (`collapse`, `wake`, `sleep-sequence`) son karede sabitlenir.
- Clawd, uyanıkken ve panel kapalıyken seyrek ve yavaş yürür. Tam ekran uygulama etkin olduğunda gizlenir.
- Bu bilgisayarda oturumla otomatik başlatma etkinleştirilmiştir; menüden değiştirilebilir.

Kalan limitler panelinde 5 saatlik ve haftalık değerler birlikte sunulduğunda solda kısa süreli limit, sağda haftalık limit görünür. Kalan oran %40 ve altına indiğinde turuncu, %15 ve altında mercan rengi kullanılır. Eski veya doğrulanmamış ölçümler soluk gösterilir. Çalışan hizmetin kartında etkinlik rozeti belirir. Parçalı çubukların altında geri sayım ve yerel sıfırlanma saati görünür.

## Telefon uygulaması (PWA)

`usage.example.com` örnek adrestir. Mobil erişim için kendi HTTPS alan adınızı `--origin` seçeneğiyle belirtin ve tüneli aynı adrese yönlendirin.

Mobil web arayüzü `https://usage.example.com` üzerinden Cloudflare Tunnel ile yayınlanır; sunucu yalnızca `127.0.0.1:48761` loopback adresinde dinler.

- **Eşleştirme:** Telefondan **Bilgisayardan onay iste** düğmesine basıldığında masaüstünde Clawd üzerinde **Onayla / Reddet** baloncuğu açılır. Yedek olarak aynı baloncuktaki veya sağ tık menüsündeki **8 haneli tek kullanımlık kod** da girilebilir.
- **Kalıcı oturum:** Eşleştirilen cihazın oturumu kalıcıdır (sunucuda 100 yıl, tarayıcıda yenilenen 400 günlük `HttpOnly`, `Secure`, `SameSite=Strict` `__Host-clawd` çerezi). Sağ üstteki çıkış düğmesi yanlışlıkla basılmalara karşı onay ister.
- **Canlı bağlantı** için `/api/events` kullanılır. 22 saniye boyunca veri gelmezse telefon bağlantıyı yeniden kurar. Ağ kesintisinde son ölçümü gösterir ve 2,5–30 saniye aralıklarla otomatik dener. Yalnızca sunucudan doğrulanmış oturum iptali geldiğinde veya çıkış yapıldığında cihaz önbelleği temizlenir.
- **Etkileşim:** Ekrandaki Clawd’a tek dokunuş uyandırır, çift dokunuş uyku sekansını başlatır (`sleep-sequence.gif`); AI çalışırken, soru/izin beklerken, eşleştirme sırasında veya çevrimdışıyken uyku/uyandırma kilitlidir. `↻` düğmesi bilgisayara uzaktan yenileme isteği gönderir (30 sn aralık sınırı, mevcut rate-limit takvimlerine uyar).
- **Aktif AI ve sıfırlanma saatleri:** Çalışan AI kartları mint rengi kenarlık ve canlı etkinlik rozetiyle vurgulanır. Sıfırlanma geri sayımının yanında yerel saat/gün bilgisi de gösterilir (`1 gün 16 sa · Sal 18:20`).
- **Servisler:**
  - `clawd-mobile.service` (kullanıcı servisi): `python3 -m clawd_pet.mobile_server --port 48761 --origin https://usage.example.com`
  - `clawd-usage-tunel.service` (kullanıcı servisi): `cloudflared` tüneli (`~/.cloudflared/clawd-usage.token`)

## Sorular, izinler ve mini bildirimler

Claude Code, yerel Codex ve Antigravity için yalnızca gözlem yapan olay bağlantıları eklenmiştir; Clawd her açılışta bu kanca dosyalarını otomatik kontrol edip eksikse veya güncellenmişse eşitler (değişiklik yoksa dosyaya dokunmaz). Soru/izin gerektiğinde Clawd bir kez elini kaldırır; küçük baloncuk uygulamanın adını ve bekleme nedenini gösterir. `Aç` ilgili uygulamayı öne getirir, `×` bildirimi görüldü olarak işaretler. Bu düğmeler AI’a yanıt göndermez, izin vermez veya izin reddetmez. Hızla otomatik çözülen talepler 800 ms süzülür.

- Claude Code: soru, izin (`PermissionRequest`, `PermissionDenied`, `Notification`), çalışma başlangıcı, bitişi ve kısıtsız `PreToolUse` etkinlik gözlem olayları; ayrıca `~/.claude/sessions/*.json` üzerinden yalnızca PID ve `status` eşitlemesi.
- Yerel Codex: aynı olaylar ve `PreToolUse` için `~/.codex/hooks.json`. **Codex bu bağlantıları ilk kurulumda veya güncellemede inceleme bekliyor olarak işaretler. Ayarlar → Hooks bölümünde `attention_hook.py codex` komutlu Clawd bağlantılarını inceleyip etkinleştirmek gerekir.** Güven kontrolü atlanmaz. Bulutta yürütülen Codex sohbetleri yerel hook çalıştırmayabilir.
- Antigravity: `PreToolUse` (`ask_question` ve araç etkinliği), model çalışması ve bitiş olayları. İzin uyarıları uygulamanın masaüstü bildiriminden alınır; Antigravity’nin belgelenmiş yerel hook listesinde ayrı bir PermissionRequest olayı yoktur.
- Gizlilik: `attention_hook.py` araç adını ve kabuk komutunu yalnızca bellekte sınıflandırıp izinli bir enum adına çevirir; dosya yolları, komutlar, istem metinleri veya argümanlar diske yazılmaz.
- KDE bildirim hattı: yalnızca bu üç AI uygulamasının bildirimleri mini baloncuğa aktarılır; izin/soru algısı yalnızca açık istem kalıplarını eşler (tamamlanan iş özetleri yanlış izin alarmı üretmez). Genel AI bildirimleri sekiz saniye görünür; soru/izin uyarıları görülene veya gerçek oturum devam edene/bitene kadar kalır.
- Codex’in yerel oturum dosyalarından yalnızca `session_meta.id`, `task_started`, `task_complete`, `turn_aborted` olay adları ve araç adları çalışma/dinlenme için izlenir. Mesajlar, model düşünceleri ve araç argümanları işlenmez veya kaydedilmez.

Bu mekanizma **olay veya masaüstü bildirimi yayımlayan kurulu uygulamaları** kapsar; herhangi bir web sitesindeki her AI sorusunu tespit ettiği iddia edilmez. Claude/Antigravity’nin zaten açık eski oturumları hook ayarlarını yeni oturumda yükleyebilir. Uygulama dışarıya olay vermiyorsa çalışma durumu bilinemez.

Clawd açıkken üç AI uygulamasının KDE açılır kartları kapalıdır; bildirim geçmişi korunur. Normal çıkışta önceki açılır bildirim ayarları geri yüklenir. Bağlantıları yeniden kurmak için `python3 -m clawd_pet.integrations --mini-notifications`; kaldırmak için aynı komuta `--remove` eklenir. Mevcut ayarlara dokunmadan yalnızca Clawd’ın komutları eklenir/çıkarılır ve ilk ayarlar yedeklenir.

Olay desteği: [Claude Code hook referansı](https://code.claude.com/docs/en/hooks), [Codex hook referansı](https://learn.chatgpt.com/docs/hooks), [Antigravity hook referansı](https://antigravity.google/docs/hooks/).

## Hesap bağlantıları

API anahtarı veya elle token girilmez. Mevcut resmî uygulama oturumları algılanır. Gerektiğinde **Giriş yap** düğmesi resmî giriş akışını açar; hesap seçimi ve varsa iki aşamalı doğrulama kullanıcı tarafından tamamlanır.

| Hizmet | Kota kaynağı | Oturum |
| --- | --- | --- |
| Claude | Claude aboneliğinin OAuth kullanım yanıtı | Yerel Claude CLI oturumu |
| Codex | Resmî Codex `app-server`, `account/rateLimits/read` | Yerel Codex / ChatGPT oturumu |
| Antigravity | Resmî uygulamanın yerel kota özeti | Yerel Antigravity uygulaması |

Antigravity açıksa yerel servis kullanılır. Uygulama kapalıyken Clawd, boş bir geçici dizinde `agy usage --json` çalıştırır. Yeni bir pencere açmaz ve projeye güven izni vermez. CLI kurulu değilse süresi geçmemiş kayıtlı oturumla uzak kota servisini dener.

Codex kimlik doğrulama hatasında kendi istemcisi üzerinden oturumu bir kez yenilemeyi dener. Claude Code oturumu süresi dolduğunda Clawd, `claude auth status --json` ile durumu kontrol eder ve değişen oturumu yeniden okur. Yerel istemci oturumu yenileyemezse kullanıcının giriş yapması gerekebilir. Geçici hatalarda son ölçüm korunur.

Hizmetlerin özel kota yanıtları sürümle değişebilir. Bilinmeyen değerler `—` gösterilir. Antigravity’nin pasif kota penceresi `%100 kalan` gibi gösterilmez. Süresi geçen ölçüm, sunucudan doğrulanana kadar yenilenmiş sayılmaz.

## Yerel veri ve çalışma biçimi

Claude kotası on dakikada, diğer hizmetler beş dakikada bir güncellenir. Paneli açmak bu süreleri kısaltmaz. Elle yenilemede Claude için en az beş dakika, diğer hizmetler için en az bir dakika beklenir. Süresi geçmiş kota pencereleri ek istek döngüsü oluşturmaz.

Kota penceresi bir sonraki olağan kontrolden önce sıfırlanırsa en erken izin verilen zamanda yeniden kontrol edilir. Geçici ağ hataları için ilk deneme 10 saniye sonradır. Sorun sürerse aralık kademeli olarak 5 dakikaya kadar çıkar. Hesaba giriş algılandığında ilgili hizmet tekrar kontrol edilir.

HTTP 429 yanıtında `Retry-After` varsa sunucunun bildirdiği süreye uyulur (en az 5 saniye). Süre belirtilmezse sırasıyla 15, 30 ve 60 dakika beklenir. Bu takvim her hizmet için ayrı kaydedilir. Elle yenileme ve yeniden başlatma hizmetin bekleme süresini atlamaz.

- Kimlik bilgileri uygulamanın deposuna veya önbelleğine kopyalanmaz, günlüğe yazılmaz.
- Yerel oturum bilgileri yalnızca ilgili resmî hizmete bağlantı için bellekte kullanılır.
- Uzak bağlantılarda TLS doğrulaması açıktır; kimlik bilgili yönlendirmeler takip edilmez.
- `~/.local/share/clawd-quota-pet/`: kota önbelleği, sorgu takvimi, tercihler, küçük olay metaverileri, önceki bildirim ayarları ve geçici KWin betiği. JSON dosyaları `0600` izinleriyle yazılır. Olay dosyaları okunduktan sonra silinir; sohbet içerikleri saklanmaz.
- KWin betiği etkin pencerenin tam ekran durumunu bildirir ve yalnızca Clawd pencerelerini görev çubuğu/geçiş listesinden gizler.
- `CLAWD_DATA_DIR` değişkeni testler için ayrı veri dizini seçer.

Bu sürüm özellikle bu bilgisayarın XWayland ve KDE ortamına göre hazırlanmıştır; başka işletim sistemlerinde destek iddiası yoktur.

## Doğrulama

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
python3 -m compileall -q clawd_pet tests
```

Testler kota dönüşümlerini, sıfırlanmayı, pasif kota pencerelerini, önbellek izinlerini, bağlantı hatalarını ve arayüz etkileşimlerini kapsar; gerçek hesaplara bağlanmaz.

## Kaldırma

```bash
python3 -m clawd_pet.install --uninstall
```

Başlatıcı ve otomatik başlatma kaydı kaldırılır. Kaynaklar ve tercihler korunur. Uygulamayı önce menüsünden kapat.

## Görseller ve depo

Bu sürüm ticari olmayan kullanım için hazırlanmıştır. Görsel kaynakları ve kullanım koşulları [ATTRIBUTION.md](ATTRIBUTION.md) dosyasında bulunur.
