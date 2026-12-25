import pandas as pd
import numpy as np
import math
from difflib import SequenceMatcher
from decimal import Decimal
from .models import HizmetListesi, TarifeKarsilastirma


def tr_lower(metin):
    """Türkçe İ/I karakterlerini bozmadan küçük harfe çevirir."""
    if not isinstance(metin, str):
        return ""
    return metin.replace('İ', 'i').replace('I', 'ı').lower()


def benzerlik_orani(a, b):
    if not isinstance(a, str) or not isinstance(b, str):
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def grup_kodu_al(kod):
    if not kod:
        return ""
    kod = str(kod).strip()
    if '-' in kod:
        return kod.split('-')[0]
    return kod


def fiyat_temizle(deger):
    """
    Excel veya HTML formundan gelen veriyi float sayıya çevirir.
    Boş veya '-' ise None döndürür.
    """
    if deger is None or pd.isna(deger):
        return None
    if isinstance(deger, (int, float, Decimal)):
        return float(deger)

    s = str(deger).replace('TL', '').replace('tl', '').replace('₺', '').replace(' ', '').strip()
    if s in ['-', '', 'None', 'nan', 'NaN']:
        return None

    try:
        # 1. Hem nokta hem virgül varsa: En sağdaki işaret ondalık ayraçtır
        if '.' in s and ',' in s:
            if s.rfind(',') > s.rfind('.'):
                s = s.replace('.', '').replace(',', '.')
            else:
                s = s.replace(',', '')
        # 2. Sadece virgül varsa
        elif ',' in s:
            if s.count(',') > 1:
                s = s.replace(',', '')
            else:
                s = s.replace(',', '.')
        # 3. Sadece nokta varsa
        elif '.' in s:
            if s.count('.') > 1:
                s = s.replace('.', '')
            else:
                parts = s.split('.')
                if len(parts[1]) == 3 and parts[0].lstrip('-').isdigit() and parts[0].lstrip('-') != '0':
                    s = s.replace('.', '')
        return float(s)
    except Exception:
        return 0.0


def fiyat_duzelt(deger):
    """Boş/geçersiz değerlerde None yerine 0.0 döndüren yardımcı fonksiyon."""
    sonuc = fiyat_temizle(deger)
    return sonuc if sonuc is not None else 0.0


def yuvarla_bes_yukari(fiyat):
    """
    Fiyatı en yakın üst 5'in katına yuvarlar.
    Örn: 3761.55 -> 3765, 3766 -> 3770
    """
    if not fiyat or fiyat <= 0:
        return 0.0
    # Kayan nokta hassasiyet sapmalarını önlemek için önce 4 haneye yuvarlıyoruz
    temiz_fiyat = round(float(fiyat), 4)
    return float(math.ceil(temiz_fiyat / 5) * 5)


def tarifeleri_karsilastir(eski_dosya_yolu, yeni_dosya_yolu):
    try:
        df_eski = pd.read_excel(eski_dosya_yolu)
        df_yeni = pd.read_excel(yeni_dosya_yolu)

        df_eski.columns = [str(c).strip() for c in df_eski.columns]
        df_yeni.columns = [str(c).strip() for c in df_yeni.columns]

        # Sütunları her iki dosya için ayrı ayrı güvenli belirle
        kod_col_yeni = next((c for c in df_yeni.columns if 'kod' in tr_lower(c)), df_yeni.columns[0])
        kod_col_eski = next((c for c in df_eski.columns if 'kod' in tr_lower(c)), df_eski.columns[0])

        ad_col_yeni = next((c for c in df_yeni.columns if 'konu' in tr_lower(c) or 'hizmet' in tr_lower(c)), df_yeni.columns[1])
        ad_col_eski = next((c for c in df_eski.columns if 'konu' in tr_lower(c) or 'hizmet' in tr_lower(c)), df_eski.columns[1])

        fiyat_col_yeni = next((c for c in df_yeni.columns if any(k in tr_lower(c) for k in ['ücret', 'fiyat', 'tutar'])), df_yeni.columns[-1])
        fiyat_col_eski = next((c for c in df_eski.columns if any(k in tr_lower(c) for k in ['ücret', 'fiyat', 'tutar'])), df_eski.columns[-1])

        sonuc_verileri = []
        eslesen_eski_kodlar = set()

        # 1. ESKİ LİSTEYİ GRUPLA
        eski_gruplar = {}
        tum_eski_kayitlar = []

        for _, row in df_eski.iterrows():
            if pd.isna(row[kod_col_eski]) or pd.isna(row[ad_col_eski]):
                continue
            kod = str(row[kod_col_eski]).strip()
            if '-' not in kod:
                continue

            ad = str(row[ad_col_eski]).strip()
            if not kod or kod == 'nan' or not ad or ad == 'nan':
                continue

            item = {
                'kod': kod,
                'ad': ad,
                'fiyat': fiyat_temizle(row[fiyat_col_eski])
            }

            grup = grup_kodu_al(kod)
            if grup not in eski_gruplar:
                eski_gruplar[grup] = []
            eski_gruplar[grup].append(item)
            tum_eski_kayitlar.append(item)

        # 2. YENİ LİSTEYİ TARA VE EŞLEŞTİR
        for _, row in df_yeni.iterrows():
            if pd.isna(row[kod_col_yeni]) or pd.isna(row[ad_col_yeni]):
                continue
            yeni_kod = str(row[kod_col_yeni]).strip()
            if '-' not in yeni_kod:
                continue

            yeni_ad = str(row[ad_col_yeni]).strip()
            if not yeni_kod or yeni_kod == 'nan' or not yeni_ad or yeni_ad == 'nan':
                continue

            yeni_fiyat = fiyat_temizle(row[fiyat_col_yeni])
            yeni_grup = grup_kodu_al(yeni_kod)

            eslesme = None
            en_yuksek_skor = 0
            durum = "Yeni Eklendi"

            adaylar = eski_gruplar.get(yeni_grup, [])
            yeni_ad_clean = tr_lower(yeni_ad).replace(" ", "")

            # A. Birebir Eşleşme
            for aday in adaylar:
                aday_ad_clean = tr_lower(aday['ad']).replace(" ", "")
                if yeni_ad_clean == aday_ad_clean:
                    eslesme = aday
                    break

            # B. Eski İsmi Birebir İçermesine Göre Eşleşme
            if eslesme is None:
                for aday in adaylar:
                    aday_ad_clean = tr_lower(aday['ad']).replace(" ", "")
                    if aday_ad_clean in yeni_ad_clean:
                        eslesme = aday
                        break

            # C. Benzerlik Eşleşmesi (%85 üstü)
            if eslesme is None:
                for aday in adaylar:
                    skor = benzerlik_orani(tr_lower(yeni_ad), tr_lower(aday['ad']))
                    if skor > 0.85 and skor > en_yuksek_skor:
                        en_yuksek_skor = skor
                        eslesme = aday

            eski_kod_str = '-'
            eski_hizmet_str = '-'
            eski_fiyat_str = '-'
            fark = '-'
            degisim_yuzde = '-'

            if eslesme:
                eslesen_eski_kodlar.add(eslesme['kod'])
                eski_kod_str = eslesme['kod']
                eski_hizmet_str = eslesme['ad']
                eski_fiyat_val = eslesme['fiyat']

                durum = "Değişmedi"
                if eski_fiyat_val is not None and yeni_fiyat is not None:
                    eski_fiyat_str = f"{eski_fiyat_val:,.2f}"
                    fark_val = yeni_fiyat - eski_fiyat_val
                    fark = f"{fark_val:,.2f}"

                    if eski_fiyat_val > 0:
                        degisim_yuzde = (fark_val / eski_fiyat_val) * 100
                        if fark_val > 0:
                            durum = "Zamlandı"
                        elif fark_val < 0:
                            durum = "İndirim"

            yeni_fiyat_gosterim = f"{yeni_fiyat:,.2f}" if yeni_fiyat is not None else '-'

            sonuc_verileri.append({
                'Yeni_Kod': yeni_kod,
                'Yeni_Hizmet': yeni_ad,
                'Yeni_Fiyat': yeni_fiyat_gosterim,
                'Eski_Kod': eski_kod_str,
                'Eski_Hizmet': eski_hizmet_str,
                'Eski_Fiyat': eski_fiyat_str,
                'Fark': fark,
                'Degisim_Yuzde': degisim_yuzde,
                'Durum': durum
            })

        # 3. LİSTEDEN ÇIKARILANLARI BUL
        for eski_item in tum_eski_kayitlar:
            if eski_item['kod'] not in eslesen_eski_kodlar:
                eski_fiyat_val = eski_item['fiyat']
                eski_fiyat_str = f"{eski_fiyat_val:,.2f}" if eski_fiyat_val is not None else '-'

                sonuc_verileri.append({
                    'Yeni_Kod': '-',
                    'Yeni_Hizmet': '-',
                    'Yeni_Fiyat': '-',
                    'Eski_Kod': eski_item['kod'],
                    'Eski_Hizmet': eski_item['ad'],
                    'Eski_Fiyat': eski_fiyat_str,
                    'Fark': '-',
                    'Degisim_Yuzde': '-',
                    'Durum': 'Listeden Çıkarıldı'
                })

        return sonuc_verileri, None

    except Exception as e:
        return None, f"Dosya işlenirken hata: {str(e)}"


def fiyat_listesi_hazirla(hedef_yil, excel_path=None, kategori=None):
    """
    Seçili kategorideki önceki ve güncel yıl asgari ücret artış oranını bulur,
    müşterinin önceki yıl teklif tutarının üzerine bu oranı ekleyip 5'in katına yuvarlar.
    """
    # 1. HEDEF YILIN VE KATEGORİNİN HİZMETLERİNİ ÇEK
    hizmet_qs = HizmetListesi.objects.filter(yil=hedef_yil)
    if kategori:
        hizmet_qs = hizmet_qs.filter(kategori=kategori)
    yeni_hizmetler = hizmet_qs.order_by('id')

    # 2. REFERANS İÇİN GEÇMİŞ YIL ASGARİ ÜCRETLERİNİ BUL
    db_eski_hizmet_map = {}

    kars_qs = TarifeKarsilastirma.objects.filter(yeni_hizmet__yil=hedef_yil)
    if kategori:
        kars_qs = kars_qs.filter(yeni_hizmet__kategori=kategori)
    karsilastirmalar = kars_qs.select_related('eski_hizmet')

    for k in karsilastirmalar:
        if k.eski_hizmet and k.yeni_hizmet:
            db_eski_hizmet_map[k.yeni_hizmet.id] = k.eski_hizmet

    # 3. MÜŞTERİ EXCELİNİ OKU VE GRUPLA
    musteri_gruplar = {}
    tum_musteri_kodlari = set()
    tum_musteri_datalari = {}
    excel_yuklendi = False

    if excel_path:
        excel_yuklendi = True
        try:
            df = pd.read_excel(excel_path)
            df.columns = [str(c).strip() for c in df.columns]

            col_kod = next((c for c in df.columns if 'kod' in tr_lower(c)), df.columns[0])
            col_ad = next((c for c in df.columns if 'konu' in tr_lower(c) or 'hizmet' in tr_lower(c)), df.columns[1])
            fiyat_sutunlari = [c for c in df.columns if any(k in tr_lower(c) for k in ['ücret', 'fiyat', 'tutar'])]
            col_fiyat = fiyat_sutunlari[0] if fiyat_sutunlari else df.columns[-1]

            for _, row in df.iterrows():
                if pd.isna(row.get(col_kod)) or pd.isna(row.get(col_ad)):
                    continue
                kod = str(row.get(col_kod, '')).strip()
                if '-' not in kod:
                    continue

                ad = str(row.get(col_ad, '')).strip()
                fiyat = fiyat_duzelt(row.get(col_fiyat, 0))

                if kod and kod != 'nan':
                    item = {'kod': kod, 'ad': ad, 'fiyat': fiyat}
                    grup = grup_kodu_al(kod)

                    if grup not in musteri_gruplar:
                        musteri_gruplar[grup] = []
                    musteri_gruplar[grup].append(item)

                    tum_musteri_kodlari.add(kod)
                    tum_musteri_datalari[kod] = item

        except Exception as e:
            print(f"Excel okuma hatası: {e}")

    # 4. EŞLEŞTİRME VE YENİ FORMÜL İLE HESAPLAMA
    sonuc_listesi = []
    eslesen_musteri_kodlari = set()

    for hizmet in yeni_hizmetler:
        yeni_kod = hizmet.hizmet_kodu
        yeni_ad = hizmet.hizmet_adi
        yeni_asgari = float(hizmet.tutar)

        eski_asgari = 0.0
        eski_hizmet_obj = db_eski_hizmet_map.get(hizmet.id)
        if eski_hizmet_obj:
            eski_asgari = float(eski_hizmet_obj.tutar)

        # Asgari Tarife Artış Oranı (%)
        asgari_fark_yuzde = 0.0
        if eski_asgari > 0 and yeni_asgari > 0:
            asgari_fark_yuzde = ((yeni_asgari - eski_asgari) / eski_asgari) * 100

        # Varsayılan Teklif Değerleri (Eski müşteri fiyatı yoksa yeni asgari baz alınır)
        musteri_eski_fiyat = 0.0
        yeni_fark_yuzde = 0.0
        yeni_musteri_fiyat = yuvarla_bes_yukari(yeni_asgari) if yeni_asgari > 0 else 0.0
        durum = "Standart"

        if excel_yuklendi:
            yeni_grup = grup_kodu_al(yeni_kod)
            adaylar = musteri_gruplar.get(yeni_grup, [])

            eslesme = None
            en_yuksek_skor = 0
            yeni_ad_clean = tr_lower(yeni_ad).replace(" ", "")

            # A. Birebir İsim Eşleşmesi
            for aday in adaylar:
                aday_ad_clean = tr_lower(aday['ad']).replace(" ", "")
                if yeni_ad_clean == aday_ad_clean:
                    eslesme = aday
                    break

            # B. Eski İsmi Birebir İçermesine Göre Eşleşme
            if eslesme is None:
                for aday in adaylar:
                    aday_ad_clean = tr_lower(aday['ad']).replace(" ", "")
                    if aday_ad_clean in yeni_ad_clean:
                        eslesme = aday
                        break

            # C. Benzerlik Eşleşmesi (%85 üstü)
            if not eslesme:
                for aday in adaylar:
                    skor = benzerlik_orani(tr_lower(yeni_ad), tr_lower(aday['ad']))
                    if skor > 0.85 and skor > en_yuksek_skor:
                        en_yuksek_skor = skor
                        eslesme = aday

            if eslesme:
                durum = "Eşleşen"
                eslesen_musteri_kodlari.add(eslesme['kod'])
                musteri_eski_fiyat = eslesme['fiyat']

                # Müşterinin geçen yıldan bir fiyatı varsa üzerine asgari artış oranını ekle
                if musteri_eski_fiyat > 0:
                    ham_yeni_fiyat = musteri_eski_fiyat * (1 + (asgari_fark_yuzde / 100))
                    yeni_musteri_fiyat = yuvarla_bes_yukari(ham_yeni_fiyat)
                    yeni_fark_yuzde = ((yeni_musteri_fiyat - musteri_eski_fiyat) / musteri_eski_fiyat) * 100
            else:
                durum = "Yeni Hizmet"

        elif not excel_yuklendi:
            durum = "Liste Oluşturma"

        sonuc_listesi.append({
            'kod': yeni_kod,
            'hizmet': yeni_ad,
            'durum': durum,
            'eski_asgari': eski_asgari,
            'yeni_asgari': yeni_asgari,
            'asgari_fark_yuzde': asgari_fark_yuzde,
            'musteri_eski_fiyat': musteri_eski_fiyat,
            'yeni_fark_yuzde': yeni_fark_yuzde,
            'yeni_musteri_fiyat': yeni_musteri_fiyat
        })

    # 5. EŞLEŞEMEYENLERİ LİSTENİN SONUNA EKLE
    if excel_yuklendi:
        for m_kod in tum_musteri_kodlari:
            if m_kod not in eslesen_musteri_kodlari:
                item = tum_musteri_datalari[m_kod]

                sonuc_listesi.append({
                    'kod': m_kod,
                    'hizmet': item['ad'],
                    'durum': 'Eşleşemeyen',
                    'eski_asgari': 0.0,
                    'yeni_asgari': 0.0,
                    'asgari_fark_yuzde': 0.0,
                    'musteri_eski_fiyat': item['fiyat'],
                    'yeni_fark_yuzde': 0.0,
                    'yeni_musteri_fiyat': 0.0
                })

    return sonuc_listesi