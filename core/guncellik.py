# core/guncellik.py
# -*- coding: utf-8 -*-
"""
"Bayat ilan" ayıklayıcı — Zeta Portföyleri, Startkey İlanları ve FSBO
İlanları ekranlarının ORTAK kemeri (04.11.2026, Meltem: "livin ilanı çok
uzun süre önce kaldırıldı ama hala güncel listemizde").

Mantık (Radarım'ın core/bolge_havuzu.py:_bayat_isaretle kuralıyla AYNI):
Senkron işleri (revy_sync.py, izmir_pazar_sync.py) export/taramada GÖRDÜĞÜ
her ilanın guncelleme_tarihi'ni her koşuda tazeler. Yayından kalkan ilanın
tarihi ise DONAR. Aynı grubun (Zeta: kaynak; Startkey/FSBO: ilçe) EN YENİ
güncelleme zamanından BAYAT_ESIK_SAAT'ten daha geride kalan kayıt "bayat"
sayılır. Göreli ölçüt olduğu için senkron işi birkaç gün durursa tüm
liste birden "bayat" olup boşalmaz; tarihi olmayan kayıt da bayat sayılmaz
(belirsiz = dışlama).
"""
from datetime import datetime, timezone, timedelta

BAYAT_ESIK_SAAT = 48


def zaman_coz(d):
    """ISO ('2026-09-20T08:16:00+00:00', 'Z' sonekli) ya da RFC822 metni
    -> tz-aware datetime; çözülemezse None."""
    if not d:
        return None
    if isinstance(d, datetime):
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    s = str(d).strip()
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        t = parsedate_to_datetime(s)
        if t is not None:
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    return None


def bayat_ayir(kayitlar, grup_fonksiyonu, zaman_alani="guncelleme_tarihi",
               esik_saat=BAYAT_ESIK_SAAT):
    """kayitlar: dict listesi. grup_fonksiyonu(kayit) -> grup anahtarı
    (örn. kaynak ya da ilçe). Dönüş: (guncel_liste, bayat_liste); sıra korunur."""
    zamanlar = [zaman_coz(k.get(zaman_alani)) for k in kayitlar]
    en_yeni = {}
    for k, t in zip(kayitlar, zamanlar):
        if t is None:
            continue
        g = grup_fonksiyonu(k)
        if g not in en_yeni or t > en_yeni[g]:
            en_yeni[g] = t
    esik = timedelta(hours=esik_saat)
    guncel, bayat = [], []
    for k, t in zip(kayitlar, zamanlar):
        g = grup_fonksiyonu(k)
        if t is not None and g in en_yeni and (en_yeni[g] - t) > esik:
            bayat.append(k)
        else:
            guncel.append(k)
    return guncel, bayat
