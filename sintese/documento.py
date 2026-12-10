"""Documento da síntese confirmada, em Markdown e PDF (sintese/docs/0011), sem LLM.

Só a versão que o dono confirmou vira documento: a decisão CONFIRMAR da execução diz qual versão, quem e
quando. Antes da primeira seção vai a Olhadinha (sintese/docs/0023). O texto é o mesmo da tela (`montagem.legivel`: citações "[evento 8.1, 0008_001_DECDESPA1]", nunca o
id_documento), com uma seção final que registra a confirmação. O PDF é desenhado pelo fpdf2 a partir do
mesmo subconjunto de Markdown que a tela entende (títulos, listas, negrito, parágrafos), com as fontes
padrão do PDF (Windows-1252, que cobre o português); caractere fora dela é aproximado ou vira "?".
"""

import re
import unicodedata
from dataclasses import dataclass

from django.utils import timezone
from fpdf import FPDF

from . import montagem, olhadinha
from .models import DecisaoGate, Execucao

_NEGRITO = re.compile(r'\*\*(.+?)\*\*')
_FORMATOS = {'md': 'text/markdown; charset=utf-8', 'pdf': 'application/pdf'}


@dataclass(frozen=True)
class Documento:
    nome: str
    tipo: str
    conteudo: bytes


def confirmacao(execucao):
    """A decisão que confirmou a execução (com a versão e o usuário), ou None se ela não está confirmada."""
    if execucao.estado != Execucao.Estado.CONFIRMADA:
        return None
    return (execucao.decisoes.filter(decisao=DecisaoGate.Decisao.CONFIRMAR)
            .select_related('versao_resultante', 'usuario').order_by('-em', '-pk').first())


def _rodape(decisao, processo):
    versao = decisao.versao_resultante
    quem = decisao.usuario.get_full_name() or decisao.usuario.get_username()
    em = timezone.localtime(decisao.em).strftime('%d/%m/%Y %H:%M')
    linhas = [f'- Confirmada por {quem} em {em}.',
              f'- Versão {versao.numero} ({versao.get_origem_display().lower()}) da execução #{decisao.execucao_id}.']
    if processo is not None:
        linhas.append(f'- {processo.ambiente}.')
    if decisao.escore is not None:
        linhas.append(f'- Escore da verificação automática: {decisao.escore}/100.')
    return '## Confirmação\n\n' + '\n'.join(linhas) + '\n'


def markdown(execucao, decisao, processo=None):
    # A Olhadinha vai antes da primeira seção, gerada dos dados da execução: a mesma em toda versão (P5).
    texto = olhadinha.com_olhadinha(decisao.versao_resultante.markdown, execucao)
    texto = montagem.legivel(texto, list(execucao.documentos.all())).rstrip()
    return f'{texto}\n\n{_rodape(decisao, processo)}'


# --- PDF -----------------------------------------------------------------------------------------

def _cp1252(texto):
    """O texto nas fontes padrão do PDF: o que não cabe no Windows-1252 é decomposto (NFKD) ou vira '?'."""
    saida = []
    for c in texto:
        try:
            c.encode('cp1252')
            saida.append(c)
        except UnicodeEncodeError:
            aproximado = unicodedata.normalize('NFKD', c).encode('cp1252', 'ignore').decode('cp1252')
            saida.append(aproximado or '?')
    return ''.join(saida)


class _Pdf(FPDF):
    def __init__(self, titulo):
        super().__init__(format='A4')
        self.core_fonts_encoding = 'windows-1252'
        self.titulo = titulo
        self.set_margins(20, 18, 20)
        self.set_auto_page_break(True, margin=18)
        self.set_title(titulo)
        self.set_creator('EloJudicial')

    def header(self):
        if self.page_no() > 1:
            self.set_font('helvetica', size=8)
            self.set_text_color(110)
            self.cell(0, 5, self.titulo, align='R')
            self.ln(8)

    def footer(self):
        self.set_y(-12)
        self.set_font('helvetica', size=8)
        self.set_text_color(110)
        self.cell(0, 5, f'Página {self.page_no()} de {{nb}}', align='C')

    def trecho(self, texto, tamanho, altura, recuo=0, marcador=None):
        """Um parágrafo (ou item de lista, com o marcador) com o negrito do Markdown."""
        margem = self.l_margin
        self.set_text_color(20)
        self.set_x(margem + recuo)
        if marcador:
            self.set_font('helvetica', size=tamanho)
            self.cell(5, altura, marcador)
            self.set_left_margin(margem + recuo + 5)  # as linhas seguintes do item alinham com o texto
        partes = _NEGRITO.split(texto)  # posições ímpares estão em negrito
        for i, parte in enumerate(partes):
            if parte:
                self.set_font('helvetica', 'B' if i % 2 else '', tamanho)
                self.write(altura, parte)
        self.set_left_margin(margem)
        self.ln(altura)


def pdf(texto_markdown, titulo):
    doc = _Pdf(_cp1252(titulo))
    doc.add_page()
    titulos = {'# ': (15, 7, 3), '## ': (12, 6, 5), '### ': (10.5, 5.5, 3)}
    for bruta in texto_markdown.splitlines():
        linha = _cp1252(bruta.rstrip())
        marcador = next((m for m in ('### ', '## ', '# ') if linha.startswith(m)), None)
        if marcador:
            tamanho, altura, antes = titulos[marcador]
            doc.ln(antes)
            doc.set_font('helvetica', 'B', tamanho)
            doc.set_text_color(20)
            doc.multi_cell(0, altura, linha[len(marcador):].replace('**', ''))
            if marcador == '## ':
                y = doc.get_y() + 0.5
                doc.set_draw_color(200)
                doc.line(doc.l_margin, y, doc.w - doc.r_margin, y)
            doc.ln(2)
        elif linha.startswith('- '):
            doc.trecho(linha[2:], 10, 5, recuo=3, marcador='\u2022')  # "•", presente no Windows-1252
            doc.ln(1)
        elif not linha.strip():
            doc.ln(2)
        else:
            doc.trecho(linha, 10, 5)
    return bytes(doc.output())


def gerar(execucao, decisao, formato, processo=None):
    """O Documento da síntese confirmada no formato ('md' ou 'pdf'). ValueError para formato desconhecido."""
    if formato not in _FORMATOS:
        raise ValueError(formato)
    texto = markdown(execucao, decisao, processo)
    numero = processo.numero if processo is not None else str(execucao.sintese.processo_id)
    nome = f'sintese-{numero}-v{decisao.versao_resultante.numero}.{formato}'
    if formato == 'md':
        return Documento(nome, _FORMATOS[formato], texto.encode('utf-8'))
    titulo = f'Síntese do processo {processo.numero_formatado}' if processo is not None else 'Síntese do processo'
    return Documento(nome, _FORMATOS[formato], pdf(texto, titulo))
