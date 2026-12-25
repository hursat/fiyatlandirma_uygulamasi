from django.db import models


class MusteriKategorisi(models.Model):
    ad = models.CharField(max_length=100, unique=True, verbose_name="Kategori Adı")
    olusturma_tarihi = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Müşteri Kategorisi"
        verbose_name_plural = "Müşteri Kategorileri"

    def __str__(self):
        return self.ad


class TarifeDosyasi(models.Model):
    kategori = models.ForeignKey(
        MusteriKategorisi,
        on_delete=models.CASCADE,
        verbose_name="Müşteri Kategorisi"
    )
    yil = models.IntegerField(verbose_name="Yeni Tarife Yılı")
    eski_yil_dosyasi = models.FileField(upload_to='tarifeler/eski/', verbose_name="Eski Yıl Listesi")
    yeni_yil_dosyasi = models.FileField(upload_to='tarifeler/yeni/', verbose_name="Yeni Yıl Listesi")
    yukleme_tarihi = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Tarife Dosyası"
        verbose_name_plural = "Tarife Dosyaları"

    def __str__(self):
        return f"{self.kategori.ad} ({self.yil}) - {self.yukleme_tarihi.strftime('%d.%m.%Y %H:%M')}"


class HizmetListesi(models.Model):
    kategori = models.ForeignKey(
        MusteriKategorisi,
        on_delete=models.CASCADE,
        related_name='hizmetler',
        verbose_name="Müşteri Kategorisi"
    )
    yil = models.IntegerField(verbose_name="Yıl")
    hizmet_kodu = models.CharField(max_length=50, verbose_name="Hizmet Kodu")
    hizmet_adi = models.TextField(verbose_name="Hizmet Adı")
    tutar = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Tutar")

    class Meta:
        unique_together = ('kategori', 'yil', 'hizmet_kodu')
        verbose_name = "Hizmet"
        verbose_name_plural = "Hizmet Listesi"

    def __str__(self):
        return f"{self.kategori.ad} | {self.yil} | {self.hizmet_kodu} | {self.hizmet_adi[:50]}"


class TarifeKarsilastirma(models.Model):
    yeni_hizmet = models.ForeignKey(
        HizmetListesi,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='yeni_karsilastirma_kaydi',
        verbose_name="Yeni Yıl Hizmeti"
    )
    eski_hizmet = models.ForeignKey(
        HizmetListesi,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eski_karsilastirma_kaydi',
        verbose_name="Eski Yıl Hizmeti"
    )
    tutar_fark = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="Fark")
    yuzde_degisim = models.FloatField(verbose_name="Yüzde Değişim")
    durum = models.CharField(max_length=50, verbose_name="Durum")
    kayit_tarihi = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Tarife Karşılaştırma"
        verbose_name_plural = "Tarife Karşılaştırmaları"

    def __str__(self):
        kod = self.yeni_hizmet.hizmet_kodu if self.yeni_hizmet else (
            self.eski_hizmet.hizmet_kodu if self.eski_hizmet else "-"
        )
        return f"{kod} - {self.durum}"