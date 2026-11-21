"""Processamento de imagens pra postagem nas redes sociais.

Objetivo principal: converter a imagem landscape do og:image (1200x630 ou
similar) para o formato VERTICAL 1080x1350 (4:5) que é o que melhor
performa no feed do Facebook e Instagram.

Estratégia: scale-to-fit com padding vertical (letterbox invertido).
Isso preserva o conteúdo original sem cortar partes importantes do prato
nem distorcer proporções.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import requests
from PIL import Image, ImageFilter

# Tamanho alvo do Facebook feed (4:5 vertical).
FB_FEED_W = 1080
FB_FEED_H = 1350

# Cor padrão do padding se nenhuma outra for escolhida.
PADDING_BRANCO = (255, 255, 255)


@dataclass
class ImagemProcessada:
    bytes: bytes
    mime: str
    nome: str


def _baixar(url: str) -> Image.Image:
    resp = requests.get(url, timeout=30, stream=True)
    resp.raise_for_status()
    img = Image.open(io.BytesIO(resp.content))
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    elif img.mode == "RGBA":
        img = img.convert("RGB")
    return img


def _ajustar_para_vertical(
    img: Image.Image,
    largura: int = FB_FEED_W,
    altura: int = FB_FEED_H,
    *,
    fundo_blur: bool = True,
) -> Image.Image:
    """Escala a imagem pra caber em largura x altura mantendo proporção,
    centraliza e completa o espaço vazio.

    Se fundo_blur=True, o fundo é uma versão BORRADA + ESCURECIDA da
    própria imagem (cinematográfico, usado por grandes marcas de comida).
    Se False, usa fundo branco liso.
    """
    orig_w, orig_h = img.size
    escala = min(largura / orig_w, altura / orig_h)
    nova_w = int(round(orig_w * escala))
    nova_h = int(round(orig_h * escala))
    thumb = img.resize((nova_w, nova_h), Image.Resampling.LANCZOS)

    # Base com as dimensões-alvo
    if fundo_blur:
        # Usa a mesma imagem ampliada/cortada + blur pesado como fundo
        fundo = img.copy()
        # cover: escala pra preencher todo o canvas, cortando o excesso
        esc_cover = max(largura / orig_w, altura / orig_h)
        fw = int(round(orig_w * esc_cover))
        fh = int(round(orig_h * esc_cover))
        fundo = fundo.resize((fw, fh), Image.Resampling.LANCZOS)
        # crop central
        esq = (fw - largura) // 2
        top = (fh - altura) // 2
        fundo = fundo.crop((esq, top, esq + largura, top + altura))
        fundo = fundo.filter(ImageFilter.GaussianBlur(radius=60))
        # escurece 35% pra dar contraste com a thumb no centro
        fundo = Image.eval(fundo, lambda p: int(p * 0.65))
        base = fundo
    else:
        base = Image.new("RGB", (largura, altura), PADDING_BRANCO)

    # Cola a thumb centralizada
    offset_x = (largura - nova_w) // 2
    offset_y = (altura - nova_h) // 2
    base.paste(thumb, (offset_x, offset_y))
    return base


def preparar_para_fanpage(url_imagem: str, *, fundo_blur: bool = True) -> ImagemProcessada:
    """Download + resize + pad pra 1080x1350. Retorna bytes JPEG prontos pra upload."""
    img = _baixar(url_imagem)
    final = _ajustar_para_vertical(img, fundo_blur=fundo_blur)
    buf = io.BytesIO()
    final.save(buf, format="JPEG", quality=90, optimize=True)
    return ImagemProcessada(bytes=buf.getvalue(), mime="image/jpeg", nome="receita.jpg")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Uso: python image_utils.py <url_imagem> [--sem-blur]")
        sys.exit(1)
    url = sys.argv[1]
    blur = "--sem-blur" not in sys.argv
    img = preparar_para_fanpage(url, fundo_blur=blur)
    saida = "/tmp/preview_fanpage.jpg"
    with open(saida, "wb") as f:
        f.write(img.bytes)
    print(f"Imagem 1080x1350 gerada em {saida} ({len(img.bytes) // 1024} KB)")
