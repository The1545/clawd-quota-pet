# Telefondan takip

Windows paketinde ilk adım için [Windows sunucu komutunu](windows.md#telefonda-görüntüleme) kullan.

[← Clawd Quota Pet](../README.md) · [Masaüstü kılavuzu](kilavuz.md)

Bilgisayardaki Clawd ölçümleri alır, telefon aynı verileri gösterir. Masaüstü uygulamasını açık tut. Aşağıdaki örneklerde `usage.example.com` yerine kendi HTTPS alan adını kullan.

1. **Mobil sunucuyu başlat.** Proje klasöründe, sanal ortam etkinken şu komutu çalıştır. Sunucu yalnızca `127.0.0.1:48761` adresinde dinler. `--origin` değeri, sunucunun kabul ettiği alan adını belirler.

   ```bash
   python3 -m clawd_pet.mobile_server --port 48761 --origin https://usage.example.com
   ```

2. **HTTPS tünelini ayarla.** Örneğin Cloudflare Tunnel ile `https://usage.example.com` adresini yerel `http://127.0.0.1:48761` hizmetine yönlendir. Oturum çerezi için HTTPS gerekir.
3. **Telefonu eşleştir.** Telefonda kendi adresini açıp **Bilgisayardan onay iste** düğmesine dokun. Masaüstünde Clawd’ın gösterdiği isteği **Onayla** ile kabul et. Tanımadığın istekleri reddet. Alternatif olarak Clawd’ın ayarlarından **Telefon eşleştir** seçeneğiyle sekiz haneli tek kullanımlık kod alabilirsin.

<p align="center"><img src="images/clawd-dashboard-v27.png" width="320" alt="Telefon ekranında örnek kota kartları ve Codex'in kod yazma durumu"></p>

## Eşleştirdikten sonra

- **Kalıcı oturum:** Eşleştirilen cihazın oturumu kalıcıdır (sunucuda 100 yıl, tarayıcıda yenilenen 400 günlük `HttpOnly`, `Secure`, `SameSite=Strict` `__Host-clawd` çerezi). Sağ üstteki çıkış düğmesi yanlışlıkla basılmalara karşı onay ister.
- **Canlı bağlantı** için `/api/events` kullanılır. 22 saniye boyunca veri gelmezse telefon bağlantıyı yeniden kurar. Ağ kesintisinde son ölçümü gösterir ve 2,5–30 saniye aralıklarla otomatik dener. Yalnızca sunucudan doğrulanmış oturum iptali geldiğinde veya çıkış yapıldığında cihaz önbelleği temizlenir.
- **Etkileşim:** Ekrandaki Clawd’a tek dokunuş uyandırır, çift dokunuş uyku sekansını başlatır (`sleep-sequence.gif`); AI çalışırken, soru/izin beklerken, eşleştirme sırasında veya çevrimdışıyken uyku/uyandırma kilitlidir. `↻` düğmesi bilgisayara uzaktan yenileme isteği gönderir (30 sn aralık sınırı, mevcut rate-limit takvimlerine uyar).
- **Aktif AI ve sıfırlanma saatleri:** Çalışan AI kartları mint rengi kenarlık ve canlı etkinlik rozetiyle vurgulanır. Sıfırlanma geri sayımının yanında yerel saat/gün bilgisi de gösterilir (`1 gün 16 sa · Sal 18:20`).

Mobil sunucuyu ve tüneli ayrı ayrı başlatman gerekir. Kaynak paket otomatik olarak bir tünel veya sistem servisi kurmaz.
