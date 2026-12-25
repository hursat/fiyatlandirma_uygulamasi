import pandas as pd
import numpy as np
import math
from difflib import SequenceMatcher
from decimal import Decimal
from openpyxl import load_workbook
from .models import HizmetListesi, TarifeKarsilastirma


def tr_lower(metin):
    """Türkçe İ/I karakterlerini bozmadan küçük harfe çevirir."""
    if not isinstance(metin, str):
        return ""
    return metin.replace('İ', 'i').replace('I', 'ı').lower()


def tr_upper(metin):
    """Türkçe i/ı karakterlerini bozmadan büyük harfe çevirir."""
    if not isinstance(metin, str):
        return ""
    return metin.replace('i', 'İ').replace('ı', 'I').upper()


def benzerlik_orani(a, b):
    if not isinstance(a, str) or not isinstance(b, str):
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def grup_kodu_al(kod):
    if not kod:
        return ""
    kod = str(kod).strip()
    prefix = kod.split('-')[0].strip() if '-' in kod else kod
    prefix_up = tr_upper(prefix)
    return 'ÖZ' if prefix_up in ['ÖZ', 'SB'] else prefix_up


def fiyat_temizle(deger, min_tutar=5.0):
    """
    Excel veya HTML formundan gelen veriyi float sayıya çevirir.
    Yüzde (%) içeren, boş olan veya min_tutar (5 TL) altında kalan değerler için None döndürür.
    """
    if deger is None or pd.isna(deger):
        return None

    if isinstance(deger, str) and '%' in deger:
        return None

    if isinstance(deger, (int, float, Decimal)):
        val = float(deger)
        return val if val >= min_tutar else None

    s = str(deger).replace('TL', '').replace('tl', '').replace('₺', '').replace(' ', '').strip()
    if s in ['-', '', 'None', 'nan', 'NaN']:
        return None

    try:
        if '.' in s and ',' in s:
            if s.rfind(',') > s.rfind('.'):
                s = s.replace('.', '').replace(',', '.')
            else:
                s = s.replace(',', '')
        elif ',' in s:
            if s.count(',') > 1:
                s = s.replace(',', '')
            else:
                s = s.replace(',', '.')
        elif '.' in s:
            if s.count('.') > 1:
                s = s.replace('.', '')
            else:
                parts = s.split('.')
                if len(parts[1]) == 3 and parts[0].lstrip('-').isdigit() and parts[0].lstrip('-') != '0':
                    s = s.replace('.', '')

        sonuc = float(s)
        return sonuc if sonuc >= min_tutar else None
    except Exception:
        return None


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
    temiz_fiyat = round(float(fiyat), 4)
    return float(math.ceil(temiz_fiyat / 5) * 5)


def excel_oku_akilli(dosya):
    """
    Excel dosyasını okur; hücre biçimi Yüzde (%) olan değerleri temizler ve
    ilk 15 satır içinde tablo başlıklarının (KOD, HİZMET KONUSU vb.) bulunduğu
    satırı otomatik tespit ederek üstteki banner/tarih/unvan satırlarını atlar.
    """
    if hasattr(dosya, 'seek'):
        dosya.seek(0)

    ham_df = None

    try:
        wb = load_workbook(dosya, data_only=True)
        ws = wb.active
        satirlar = []
        for row in ws.iter_rows():
            satir_degerleri = []
            for cell in row:
                val = cell.value
                fmt = str(cell.number_format or '')
                if val is not None and '%' in fmt:
                    val = None
                satir_degerleri.append(val)
            satirlar.append(satir_degerleri)
        wb.close()
        ham_df = pd.DataFrame(satirlar)
    except Exception:
        if hasattr(dosya, 'seek'):
            dosya.seek(0)
        ham_df = pd.read_excel(dosya, header=None)

    if ham_df is None or ham_df.empty:
        return pd.DataFrame()

    baslik_satir_idx = 0
    tarama_limiti = min(15, len(ham_df))

    for idx in range(tarama_limiti):
        dolu_hucreler = [
            tr_lower(str(deger).strip())
            for deger in ham_df.iloc[idx]
            if not pd.isna(deger) and str(deger).strip() != ''
        ]
        if len(dolu_hucreler) < 2:
            continue

        kod_var = any(h == 'kod' or h.startswith('kod') for h in dolu_hucreler)
        icerik_var = any(
            any(k in h for k in ['hizmet', 'konu', 'açıklama', 'ücret', 'fiyat', 'tutar'])
            for h in dolu_hucreler
        )

        if kod_var and icerik_var:
            baslik_satir_idx = idx
            break

    ham_basliklar = ham_df.iloc[baslik_satir_idx]
    temiz_basliklar = [
        str(col).strip() if not pd.isna(col) and str(col).strip() != '' else f'SUTUN_{i}'
        for i, col in enumerate(ham_basliklar)
    ]

    veri_df = ham_df.iloc[baslik_satir_idx + 1:].copy()
    veri_df.columns = temiz_basliklar
    veri_df.reset_index(drop=True, inplace=True)
    return veri_df


def gecerli_hizmet_satiri_mi(kod_ham, ad_ham):
    """
    Satırın gerçek bir hizmet kalemi (Örn: İHR-1 veya DAN-2-1) olup olmadığını kontrol eder.
    """
    if pd.isna(kod_ham) or pd.isna(ad_ham):
        return False

    kod = str(kod_ham).strip()
    ad = str(ad_ham).strip()

    if not kod or not ad:
        return False
    if kod.lower() in ['nan', 'none'] or ad.lower() in ['nan', 'none']:
        return False

    if '-' not in kod or kod.startswith('-') or kod.endswith('-'):
        return False

    if len(kod) > 20:
        return False

    parcalar = kod.split('-', 1)
    prefix = parcalar[0].strip()
    suffix = parcalar[1].strip()

    if not prefix or not suffix or ' ' in prefix or len(prefix) > 10:
        return False

    return True


def sutunlari_bul(df):
    """DataFrame içinden Kod, Hizmet Konusu ve Fiyat sütunlarını güvenli şekilde seçer."""
    kod_col = next((c for c in df.columns if 'kod' in tr_lower(c)), df.columns[0])
    ad_col = next(
        (c for c in df.columns if any(k in tr_lower(c) for k in ['konu', 'hizmet', 'açıklama'])),
        df.columns[1] if len(df.columns) > 1 else df.columns[0]
    )
    varsayilan_fiyat_col = df.columns[2] if len(df.columns) > 2 else df.columns[-1]
    fiyat_col = next(
        (c for c in df.columns if any(k in tr_lower(c) for k in ['ücret', 'fiyat', 'tutar'])),
        varsayilan_fiyat_col
    )
    return kod_col, ad_col, fiyat_col


def baglam_adi_hesapla(kod, kod_ad_haritasi, son_ana_ad):
    """
    Alt kalemler (Örn: örn-2-1) için üst hizmetin adını (örn-2),
    tek tireli kalemler için ise bir önceki ana hizmetin adını bağlam olarak döndürür.
    """
    if kod.count('-') >= 2:
        ust_kod = tr_lower(kod.rsplit('-', 1)[0].strip())
        if ust_kod in kod_ad_haritasi:
            return kod_ad_haritasi[ust_kod]
    return son_ana_ad


def en_iyi_eslesmeyi_bul(yeni_kod, yeni_ad, yeni_baglam_ad, adaylar):
    """
    Adaylar arasından en uygun eski hizmeti bulur (1'e 1 kısıtlaması yoktur).
    İsim benzerliği eşit olan adaylar arasında üst hizmet bağlamına (baglam_ad)
    ve hizmet kodunun aynı olmasına (örn-2-1 == örn-2-1) göre seçim yapar.
    """
    if not adaylar:
        return None

    yeni_kod_clean = tr_lower(yeni_kod).replace(" ", "")
    yeni_ad_clean = tr_lower(yeni_ad).replace(" ", "")
    yeni_baglam_low = tr_lower(yeni_baglam_ad)

    def baglam_ve_kod_skoru(aday):
        aday_baglam_low = tr_lower(aday.get('baglam_ad', ''))
        if yeni_baglam_low and aday_baglam_low:
            b_skor = benzerlik_orani(yeni_baglam_low, aday_baglam_low)
        else:
            b_skor = 0.0
        kod_esit = 1 if tr_lower(aday['kod']).replace(" ", "") == yeni_kod_clean else 0
        return (round(b_skor, 1), kod_esit, b_skor)

    # A. Birebir İsim Eşleşmesi
    birebir_adaylar = [
        aday for aday in adaylar
        if tr_lower(aday['ad']).replace(" ", "") == yeni_ad_clean
    ]
    if birebir_adaylar:
        return max(birebir_adaylar, key=baglam_ve_kod_skoru)

    # B. Eski İsmi Birebir İçermesine Göre Eşleşme
    kapsanan_adaylar = []
    for aday in adaylar:
        aday_ad_clean = tr_lower(aday['ad']).replace(" ", "")
        if aday_ad_clean and aday_ad_clean in yeni_ad_clean:
            kapsanan_adaylar.append(aday)
    if kapsanan_adaylar:
        return max(
            kapsanan_adaylar,
            key=lambda aday: (len(tr_lower(aday['ad']).replace(" ", "")), *baglam_ve_kod_skoru(aday))
        )

    # C. Benzerlik Eşleşmesi (%85 üstü)
    benzer_adaylar = []
    yeni_ad_low = tr_lower(yeni_ad)
    for aday in adaylar:
        skor = benzerlik_orani(yeni_ad_low, tr_lower(aday['ad']))
        if skor > 0.85:
            benzer_adaylar.append((skor, aday))
    if benzer_adaylar:
        return max(
            benzer_adaylar,
            key=lambda item: (round(item[0], 4), *baglam_ve_kod_skoru(item[1]))
        )[1]

    return None


def karsilastirma_tablosu_uret(yeni_kayitlar, eski_kayitlar):
    """
    yeni_kayitlar üzerindeki eslesen_eski_id bilgilerine göre fiyat farklarını,
    değişim yüzdelerini, durumları ve 'Listeden Çıkarıldı' satırlarını üretir.
    """
    eski_map = {str(item['eski_id']): item for item in eski_kayitlar}
    kullanilan_eski_idler = set()
    sonuc_verileri = []

    for y_item in yeni_kayitlar:
        yeni_kod = y_item['kod']
        yeni_ad = y_item['ad']
        yeni_fiyat = y_item.get('fiyat')
        eski_id = str(y_item.get('eslesen_eski_id') or '-')

        eslesme = eski_map.get(eski_id) if eski_id != '-' else None

        eski_kod_str = '-'
        eski_hizmet_str = '-'
        eski_fiyat_str = '-'
        fark = '-'
        degisim_yuzde = '-'
        durum = "Yeni Eklendi"

        if eslesme:
            kullanilan_eski_idler.add(eski_id)
            eski_kod_str = eslesme['kod']
            eski_hizmet_str = eslesme['ad']
            eski_fiyat_val = eslesme.get('fiyat')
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
            elif eski_fiyat_val is not None:
                eski_fiyat_str = f"{eski_fiyat_val:,.2f}"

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

    # Hiçbir yeni kalemle eşleşmeyen eski kalemleri 'Listeden Çıkarıldı' olarak ekle
    for eski_item in eski_kayitlar:
        if str(eski_item['eski_id']) not in kullanilan_eski_idler:
            eski_fiyat_val = eski_item.get('fiyat')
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

    return sonuc_verileri


def tarifeleri_karsilastir(eski_dosya_yolu, yeni_dosya_yolu):
    try:
        df_eski = excel_oku_akilli(eski_dosya_yolu)
        df_yeni = excel_oku_akilli(yeni_dosya_yolu)

        kod_col_eski, ad_col_eski, fiyat_col_eski = sutunlari_bul(df_eski)
        kod_col_yeni, ad_col_yeni, fiyat_col_yeni = sutunlari_bul(df_yeni)

        # 1. ESKİ LİSTEYİ OKU VE GRUPLA
        eski_gruplar = {}
        tum_eski_kayitlar = []
        eski_kod_ad_haritasi = {}
        son_ana_ad_eski = {}

        for _, row in df_eski.iterrows():
            if not gecerli_hizmet_satiri_mi(row.get(kod_col_eski), row.get(ad_col_eski)):
                continue

            kod = str(row[kod_col_eski]).strip()
            ad = str(row[ad_col_eski]).strip()
            grup = grup_kodu_al(kod)

            baglam_ad = baglam_adi_hesapla(kod, eski_kod_ad_haritasi, son_ana_ad_eski.get(grup, ''))
            eski_kod_ad_haritasi[tr_lower(kod)] = ad
            if kod.count('-') == 1:
                son_ana_ad_eski[grup] = ad

            item = {
                'eski_id': str(len(tum_eski_kayitlar)),
                'kod': kod,
                'ad': ad,
                'fiyat': fiyat_temizle(row.get(fiyat_col_eski)),
                'grup': grup,
                'baglam_ad': baglam_ad
            }

            eski_gruplar.setdefault(grup, []).append(item)
            tum_eski_kayitlar.append(item)

        # 2. YENİ LİSTEYİ OKU VE OTOMATİK EŞLEŞTİR
        yeni_kayitlar = []
        yeni_kod_ad_haritasi = {}
        son_ana_ad_yeni = {}

        for _, row in df_yeni.iterrows():
            if not gecerli_hizmet_satiri_mi(row.get(kod_col_yeni), row.get(ad_col_yeni)):
                continue

            yeni_kod = str(row[kod_col_yeni]).strip()
            yeni_ad = str(row[ad_col_yeni]).strip()
            yeni_fiyat = fiyat_temizle(row.get(fiyat_col_yeni))
            yeni_grup = grup_kodu_al(yeni_kod)

            yeni_baglam_ad = baglam_adi_hesapla(
                yeni_kod, yeni_kod_ad_haritasi, son_ana_ad_yeni.get(yeni_grup, '')
            )
            yeni_kod_ad_haritasi[tr_lower(yeni_kod)] = yeni_ad
            if yeni_kod.count('-') == 1:
                son_ana_ad_yeni[yeni_grup] = yeni_ad

            adaylar = eski_gruplar.get(yeni_grup, [])
            eslesme = en_iyi_eslesmeyi_bul(yeni_kod, yeni_ad, yeni_baglam_ad, adaylar)

            yeni_kayitlar.append({
                'yeni_id': str(len(yeni_kayitlar)),
                'kod': yeni_kod,
                'ad': yeni_ad,
                'fiyat': yeni_fiyat,
                'grup': yeni_grup,
                'eslesen_eski_id': eslesme['eski_id'] if eslesme else None
            })

        sonuc_verileri = karsilastirma_tablosu_uret(yeni_kayitlar, tum_eski_kayitlar)
        return sonuc_verileri, yeni_kayitlar, tum_eski_kayitlar, None

    except Exception as e:
        return None, None, None, f"Dosya işlenirken hata: {str(e)}"


def fiyat_listesi_hazirla(hedef_yil, excel_path=None, kategori=None):
    """
    Seçili kategorideki önceki ve güncel yıl asgari ücret artış oranını bulur,
    müşterinin önceki yıl teklif tutarının üzerine bu oranı ekleyip 5'in katına yuvarlar.
    """
    hizmet_qs = HizmetListesi.objects.filter(yil=hedef_yil)
    if kategori:
        hizmet_qs = hizmet_qs.filter(kategori=kategori)
    yeni_hizmetler = list(hizmet_qs.order_by('id'))

    db_eski_hizmet_map = {}
    kars_qs = TarifeKarsilastirma.objects.filter(yeni_hizmet__yil=hedef_yil)
    if kategori:
        kars_qs = kars_qs.filter(yeni_hizmet__kategori=kategori)
    karsilastirmalar = kars_qs.select_related('eski_hizmet')

    for k in karsilastirmalar:
        if k.eski_hizmet and k.yeni_hizmet:
            db_eski_hizmet_map[k.yeni_hizmet.id] = k.eski_hizmet

    # MÜŞTERİ EXCELİNİ OKU VE GRUPLA
    musteri_gruplar = {}
    tum_musteri_kodlari = set()
    tum_musteri_datalari = {}
    excel_yuklendi = False

    if excel_path:
        excel_yuklendi = True
        df = excel_oku_akilli(excel_path)
        col_kod, col_ad, col_fiyat = sutunlari_bul(df)

        m_kod_ad_haritasi = {}
        son_ana_ad_m = {}

        for _, row in df.iterrows():
            if not gecerli_hizmet_satiri_mi(row.get(col_kod), row.get(col_ad)):
                continue

            kod = str(row.get(col_kod, '')).strip()
            ad = str(row.get(col_ad, '')).strip()
            fiyat = fiyat_duzelt(row.get(col_fiyat, 0))
            grup = grup_kodu_al(kod)

            baglam_ad = baglam_adi_hesapla(kod, m_kod_ad_haritasi, son_ana_ad_m.get(grup, ''))
            m_kod_ad_haritasi[tr_lower(kod)] = ad
            if kod.count('-') == 1:
                son_ana_ad_m[grup] = ad

            item = {'kod': kod, 'ad': ad, 'fiyat': fiyat, 'baglam_ad': baglam_ad}
            musteri_gruplar.setdefault(grup, []).append(item)

            tum_musteri_kodlari.add(kod)
            tum_musteri_datalari[kod] = item

    # EŞLEŞTİRME VE HESAPLAMA
    sonuc_listesi = []
    eslesen_musteri_kodlari = set()
    db_kod_ad_haritasi = {}
    son_ana_ad_db = {}

    for hizmet in yeni_hizmetler:
        yeni_kod = hizmet.hizmet_kodu
        yeni_ad = hizmet.hizmet_adi
        yeni_asgari = float(hizmet.tutar)
        yeni_grup = grup_kodu_al(yeni_kod)

        yeni_baglam_ad = baglam_adi_hesapla(
            yeni_kod, db_kod_ad_haritasi, son_ana_ad_db.get(yeni_grup, '')
        )
        db_kod_ad_haritasi[tr_lower(yeni_kod)] = yeni_ad
        if yeni_kod.count('-') == 1:
            son_ana_ad_db[yeni_grup] = yeni_ad

        eski_asgari = 0.0
        eski_hizmet_obj = db_eski_hizmet_map.get(hizmet.id)
        if eski_hizmet_obj:
            eski_asgari = float(eski_hizmet_obj.tutar)

        asgari_fark_yuzde = 0.0
        if eski_asgari > 0 and yeni_asgari > 0:
            asgari_fark_yuzde = ((yeni_asgari - eski_asgari) / eski_asgari) * 100

        musteri_eski_fiyat = 0.0
        yeni_fark_yuzde = 0.0
        yeni_musteri_fiyat = yuvarla_bes_yukari(yeni_asgari) if yeni_asgari > 0 else 0.0
        durum = "Standart"

        if excel_yuklendi:
            adaylar = musteri_gruplar.get(yeni_grup, [])
            eslesme = en_iyi_eslesmeyi_bul(yeni_kod, yeni_ad, yeni_baglam_ad, adaylar)

            if eslesme:
                durum = "Eşleşen"
                eslesen_musteri_kodlari.add(eslesme['kod'])
                musteri_eski_fiyat = eslesme['fiyat']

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

    # EŞLEŞEMEYENLERİ LİSTENİN SONUNA EKLE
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