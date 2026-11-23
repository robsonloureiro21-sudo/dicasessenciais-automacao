"""Banco de imagens virais no Google Drive.

Lê a pasta "Dicas Essenciais - Virais" (ID em DRIVE_FOLDER_ID) usando
Service Account. Lista imagens disponíveis, escolhe uma (evitando
repetir recentes) e baixa os bytes JPEG prontos pra upload no Facebook.

Variáveis de ambiente:
    GOOGLE_DRIVE_CREDENTIALS_JSON   — JSON completo da Service Account
                                      (conteúdo do arquivo .json)
"""
from __future__ import annotations

import io
import json
import os
import random
from dataclasses import dataclass
from typing import Optional

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

DRIVE_FOLDER_ID = "1Ws-KW6WcxKaA4sBHDFZCorkdED4MD0GX"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
MIME_IMAGEM = (
    "image/png",
    "image/jpeg",
    "image/webp",
)


@dataclass
class ImagemViral:
    file_id: str
    nome: str
    mime: str


def _cliente():
    """Monta o cliente Drive usando as credenciais da Service Account."""
    cred_json = os.environ.get("GOOGLE_DRIVE_CREDENTIALS_JSON", "").strip()
    if not cred_json:
        raise RuntimeError(
            "GOOGLE_DRIVE_CREDENTIALS_JSON ausente. "
            "Cole o conteúdo do arquivo .json da Service Account no Secret."
        )
    try:
        info = json.loads(cred_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GOOGLE_DRIVE_CREDENTIALS_JSON não é JSON válido: {exc}")
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def listar_imagens(folder_id: str = DRIVE_FOLDER_ID) -> list[ImagemViral]:
    """Lista todas as imagens (png/jpeg/webp) na pasta do Drive."""
    drive = _cliente()
    mime_q = " or ".join(f"mimeType='{m}'" for m in MIME_IMAGEM)
    query = f"'{folder_id}' in parents and ({mime_q}) and trashed=false"
    resultados: list[ImagemViral] = []
    page_token: Optional[str] = None
    while True:
        resp = drive.files().list(
            q=query,
            fields="nextPageToken, files(id, name, mimeType)",
            pageSize=1000,
            pageToken=page_token,
        ).execute()
        for f in resp.get("files", []):
            resultados.append(
                ImagemViral(file_id=f["id"], nome=f["name"], mime=f["mimeType"])
            )
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return resultados


def baixar_imagem(file_id: str) -> bytes:
    """Baixa os bytes de uma imagem do Drive."""
    drive = _cliente()
    buf = io.BytesIO()
    req = drive.files().get_media(fileId=file_id)
    downloader = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return buf.getvalue()


def escolher_imagem(
    *,
    slugs_recentes: set[str] | None = None,
    seed: int | None = None,
) -> ImagemViral:
    """Escolhe uma imagem aleatória da pasta, evitando as recentemente usadas.

    `slugs_recentes` é um set de nomes de arquivo (sem extensão) que foram
    usadas recentemente — a função tenta evitar reusar essas.
    """
    imagens = listar_imagens()
    if not imagens:
        raise RuntimeError(f"Nenhuma imagem encontrada na pasta Drive {DRIVE_FOLDER_ID}")

    if slugs_recentes:
        disponiveis = [
            i for i in imagens if _nome_sem_ext(i.nome) not in slugs_recentes
        ]
        if disponiveis:
            imagens = disponiveis

    rng = random.Random(seed) if seed is not None else random
    return rng.choice(imagens)


def _nome_sem_ext(nome: str) -> str:
    """'Leite de Passaro.png' -> 'Leite de Passaro'"""
    return nome.rsplit(".", 1)[0] if "." in nome else nome


if __name__ == "__main__":
    print(f"Listando imagens em folder_id={DRIVE_FOLDER_ID}...")
    imagens = listar_imagens()
    print(f"Total: {len(imagens)}")
    for img in imagens[:10]:
        print(f"  {img.file_id}  {img.nome}  ({img.mime})")
    if len(imagens) > 10:
        print(f"  ... e mais {len(imagens) - 10}")
