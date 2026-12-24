"""Botão "Procurar atualização": versões, leitura da release, download conferido e o que a tela recebe.
Nada vai para a internet (a resposta do GitHub e o download são simulados) e o instalador nunca é aberto."""

import hashlib
import io
import os
from unittest import mock

from tests.base import TesteBase

from core import atualizacao as at


def release(tag="v9.0", conteudo=b"MZ" + b"\0" * 100, digest=True):
    return {"tag_name": tag, "name": f"Otimizador Windows 11 {tag[1:]}", "body": "Novidades", "published_at": "2026-12-21T00:00:00Z",
            "html_url": "https://github.com/salexnht/otimizador-windows-11/releases/tag/" + tag,
            "assets": [{"name": "codigo.zip", "browser_download_url": "https://github.com/x/codigo.zip", "size": 1},
                       {"name": f"Instalar.Otimizador.Windows.11.{tag[1:]}.exe", "size": len(conteudo),
                        "browser_download_url": f"https://github.com/salexnht/otimizador-windows-11/releases/download/{tag}/i.exe",
                        "digest": ("sha256:" + hashlib.sha256(conteudo).hexdigest()) if digest else None}]}


class _Resposta(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TestVersoes(TesteBase):
    def test_compara_numeros_e_nao_texto(self):
        self.assertTrue(at.e_mais_nova("v2.10", "2.9"))
        self.assertTrue(at.e_mais_nova("2.2", "2.1"))
        self.assertTrue(at.e_mais_nova("2.1.1", "2.1"))
        self.assertFalse(at.e_mais_nova("v2.1", "2.1"))
        self.assertFalse(at.e_mais_nova("2.0", "2.1"))
        self.assertFalse(at.e_mais_nova("sem-numero", "2.1"))


class TestVerificar(TesteBase):
    def test_release_nova(self):
        with mock.patch.object(at, "_ler_json", return_value=release("v9.0")):
            r = at.verificar()
        self.assertTrue(r["nova"])
        self.assertEqual(r["versao"], "9.0")
        self.assertTrue(r["arquivo"]["nome"].endswith(".exe"))       # pega o instalador, não o .zip
        self.assertEqual(len(r["arquivo"]["sha256"]), 64)
        self.assertNadaBloqueado()

    def test_mesma_versao(self):
        from core.versao import VERSAO
        with mock.patch.object(at, "_ler_json", return_value=release("v" + VERSAO)):
            self.assertFalse(at.verificar()["nova"])

    def test_sem_internet_nao_quebra(self):
        with mock.patch.object(at, "_ler_json", side_effect=OSError("sem rede")):
            r = at.verificar()
        self.assertIn("GitHub", r["erro"])


class TestBaixar(TesteBase):
    def _baixar(self, conteudo, arquivo):
        with mock.patch.object(at, "pasta_download", return_value=os.path.join(self.trava.pasta_temp, "atualizacao")), \
                mock.patch.object(at.urllib.request, "urlopen", return_value=_Resposta(conteudo)):
            return at.baixar(arquivo)

    def _arquivo(self, conteudo, **troca):
        a = release(conteudo=conteudo)["assets"][1]
        sha = a["digest"].split(":", 1)[1]
        return {"nome": a["name"], "url": a["browser_download_url"], "tamanho": a["size"], "sha256": sha, **troca}

    def test_download_conferido(self):
        conteudo = b"MZ" + os.urandom(5000)
        caminho = self._baixar(conteudo, self._arquivo(conteudo))
        with open(caminho, "rb") as f:
            self.assertEqual(f.read(), conteudo)

    def test_sha256_diferente_e_recusado(self):
        conteudo = b"MZ" + os.urandom(500)
        with self.assertRaisesRegex(at.ErroAtualizacao, "SHA-256"):
            self._baixar(conteudo, self._arquivo(conteudo, sha256="0" * 64))

    def test_incompleto_e_recusado(self):
        conteudo = b"MZ" + os.urandom(500)
        with self.assertRaisesRegex(at.ErroAtualizacao, "incompleto"):
            self._baixar(conteudo[:100], self._arquivo(conteudo))

    def test_nao_executavel_e_recusado(self):
        conteudo = b"<html>erro</html>"
        with self.assertRaisesRegex(at.ErroAtualizacao, "não é um instalador"):
            self._baixar(conteudo, self._arquivo(conteudo))

    def test_so_baixa_do_github(self):
        with self.assertRaisesRegex(at.ErroAtualizacao, "inesperado"):
            at.baixar({"nome": "x.exe", "url": "https://exemplo.com/x.exe", "tamanho": 1})


class TestInstalar(TesteBase):
    def test_ambiente_sem_variaveis_do_pyinstaller(self):
        with mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "x", "_PYI_APPLICATION_HOME_DIR": "y"}):
            env = at.ambiente_limpo()
        self.assertFalse([k for k in env if k.startswith("_PYI_")])
        self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertIn("/NOCLOSEAPPLICATIONS", at.PARAMETROS_INSTALADOR)


class TestPonte(TesteBase):
    def _api(self, rel, instalado=True):
        from webui.ponte import Api
        api = Api(admin=True, diagnostico=False)
        with mock.patch.object(at, "_ler_json", return_value=rel), mock.patch.object(at, "instalado", return_value=instalado):
            api.atualizacao_verificar()
        return api

    def test_simulacao_nao_baixa_nem_instala(self):
        api = self._api(release("v9.0"))
        with mock.patch.object(at, "baixar") as baixar:
            r = api.atualizacao_instalar()
        self.assertEqual(r, {"iniciado": False, "motivo": "simulacao"})
        baixar.assert_not_called()
        self.assertNadaBloqueado()

    def test_portatil_abre_a_pagina(self):
        r = self._api(release("v9.0"), instalado=False).atualizacao_instalar()
        self.assertEqual(r["motivo"], "portatil")
        self.assertTrue(r["pagina"].startswith("https://github.com/"))

    def test_sem_versao_nova_nao_faz_nada(self):
        from core.versao import VERSAO
        r = self._api(release("v" + VERSAO)).atualizacao_instalar()
        self.assertEqual(r["motivo"], "sem_novidade")
