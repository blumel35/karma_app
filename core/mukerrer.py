# core/mukerrer.py
# -*- coding: utf-8 -*-
"""
Mükerrer (aynı talebin tekrar gönderilmesi) birleştirici — 04.11.2026,
Meltem: "aynı talep 3 defa gelmiş, danışman art arda mail attı".

Mail sisteminin mevcut koruması yalnız AYNI maili ikinci kez çekmeyi engelliyor
(mail kimliği / gönderen+tarih+konu+içerik özeti). Danışman aynı talebi yeniden
gönderirse yeni mail sayıldığı için ayrı kayıt oluşuyor. Burada, EKRANA gelirken
(veritabanından hiçbir şey silinmeden) aynı gönderenin aynı talepleri tek kayıtta
birleştirilir: en yeni kayıt tutulur, 'mukerrer_adet' ve 'mukerrer_tarihleri'
alanları eklenir.

Aynı talep sayılma ölçütü (gönderen + EN AZ BİR eşleşme, pencere içinde):
  - mail gövdesi (normalize) aynı, ya da
  - işlem tipi + mülk tipi + ilçeler + bölge/mahalle + oda + bütçe aynı
    (bölge/mahalle boşsa özet metni aynı).
Gönderen adı büyük/küçük harf ve Türkçe karakter farkı yok sayılarak karşılaştırılır.
"""
import hashlib
import re
from datetime import timedelta

from core.guncellik import zaman_coz

MUKERRER_GUN = 14
_HARF = "0-9a-zçğıöşü"


def _n(s):
    s = str(s or "").replace("İ", "i").replace("I", "ı").lower()
    return " ".join(re.sub(rf"[^{_HARF}]+", " ", s).split())


def _anahtarlar(v):
    gonderen = _n(v.get("talep_eden_danisan"))
    if not gonderen:
        return []
    anahtarlar = []
    govde = _n(v.get("mail_icerigi"))
    if len(govde) >= 30:
        anahtarlar.append(("g", gonderen, hashlib.md5(govde.encode("utf-8")).hexdigest()))
    ilceler = v.get("ilceler") if isinstance(v.get("ilceler"), list) else []
    ilce_k = tuple(sorted({_n(i) for i in ilceler if i} or ({_n(v.get("ilce"))} if v.get("ilce") else set())))
    ortak = (_n(v.get("islem_tipi")), _n(v.get("mulk_tipi")), ilce_k, _n(v.get("oda_sayisi_m2")), _n(v.get("max_butce")))
    bolge = _n(v.get("bolge_mahalle"))
    if bolge:
        anahtarlar.append(("y", gonderen) + ortak + (bolge,))
    else:
        ozet = _n(v.get("ozet"))
        if len(ozet) >= 15:
            anahtarlar.append(("o", gonderen) + ortak + (ozet,))
    return anahtarlar


def _zaman(v):
    return zaman_coz(v.get("kayit_tarihi")) or zaman_coz(v.get("created_at"))


def mukerrer_birlestir(satirlar, gun=MUKERRER_GUN):
    """alici_talepleri satırlarını (sözlük listesi) döndürür: mükerrerler en yeni kayıtta birleşmiş,
    kalan sıra korunmuş. Tarihi okunamayan kayıt asla birleştirilmez."""
    if not satirlar:
        return satirlar
    sirali = sorted(
        (i for i in range(len(satirlar)) if _zaman(satirlar[i]) is not None),
        key=lambda i: _zaman(satirlar[i]), reverse=True,
    )
    pencere = timedelta(days=gun)
    gruplar = []                       # her grup: {"en_yeni": i, "uyeler": [i...], "t": datetime}
    anahtar_grup = {}                  # anahtar -> [grup indeksleri]
    for i in sirali:
        t = _zaman(satirlar[i])
        bulunan = None
        anahtarlar = _anahtarlar(satirlar[i])
        for a in anahtarlar:
            for gi in anahtar_grup.get(a, []):
                if gruplar[gi]["t"] - t <= pencere:
                    bulunan = gi
                    break
            if bulunan is not None:
                break
        if bulunan is None:
            gruplar.append({"en_yeni": i, "uyeler": [i], "t": t})
            bulunan = len(gruplar) - 1
        else:
            gruplar[bulunan]["uyeler"].append(i)
        for a in anahtarlar:
            anahtar_grup.setdefault(a, [])
            if bulunan not in anahtar_grup[a]:
                anahtar_grup[a].append(bulunan)

    atilan = set()
    for g in gruplar:
        if len(g["uyeler"]) > 1:
            temsilci = satirlar[g["en_yeni"]]
            temsilci["mukerrer_adet"] = len(g["uyeler"])
            temsilci["mukerrer_tarihleri"] = [
                satirlar[j].get("kayit_tarihi") or satirlar[j].get("created_at") for j in g["uyeler"]
            ]
            atilan.update(j for j in g["uyeler"] if j != g["en_yeni"])
    return [v for i, v in enumerate(satirlar) if i not in atilan]
