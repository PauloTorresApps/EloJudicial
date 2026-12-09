# 0024. Página desenhada vai para o OCR

- **Status:** Aceita (implementada; status corrigido na conferência de 2026-12-09)
- **Data:** 2026-12-08
- **Origem:** problema encontrado pelo usuário (cálculos de pena de um processo de execução penal do TJTO)
- **Complementa:** [0013](0013-deteccao-de-texto-por-pagina.md)

## Contexto
Dois cálculos de pena de um processo de execução penal do TJTO foram
gerados na Calculadora de Execução Penal do CNJ e salvos em PDF pelo doPDF. O doPDF imprimiu o
texto como **curvas vetoriais**: a página não tem fonte, camada de texto nem imagem de scan.
Pela regra da 0013 (menos de 20 caracteres e nenhuma imagem grande), as três páginas de cada
cálculo eram classificadas como **em branco**, não iam para o OCR, e o arquivo ficava "Sem
texto". O texto, no entanto, está na página, e as decisões de progressão o apreciam.

## Decisão
- Cada página guarda uma nova métrica, `desenho`: o tamanho em bytes, descomprimido, do fluxo
  de desenho da página (`/Contents`, inclusive quando vem em partes).
- Na regra de classificação, um **desenho grande** (pelo menos 200 mil bytes,
  `Limiares.desenho_grande_bytes`) conta como a imagem grande: com menos de 20 caracteres, ou com
  menos de 300 (página com carimbo), a página é "Digitalizada" e vai para o OCR.
- O OCR já renderiza a página inteira, então lê o texto desenhado sem mudança nenhuma.
- O `estatisticas_extracao --simular` também recebe a métrica, então o limiar pode ser
  calibrado como os outros ([0014](0014-medicao-e-calibracao-dos-limiares.md)).

## Motivos
- Medição em 2026-12-08, nos 79 PDFs distintos do dev: todas as páginas com pouco texto e sem
  imagem grande tinham menos de 10 KB de desenho, e as únicas acima de 50 KB eram as 6 páginas
  desenhadas dos dois cálculos (330 KB a 1,7 MB). O limiar de 200 KB tem folga dos dois lados.
- O sinal é barato: o fluxo já é decodificado pelo pypdf para extrair o texto.
- Contar operadores de caminho (`m`, `l`, `c`) seria mais específico, mas custaria um parser do
  fluxo; o tamanho bastou para separar os casos reais.

## Consequências
- Uma página só de gráficos ou diagramas, sem texto, também vai para o OCR. O custo é uma leitura
  a mais, e o resultado sai "ilegível" se não houver texto.
- O texto do OCR de uma tabela sai célula a célula, uma por linha, na ordem de leitura. A síntese
  recebe os números, mas sem a estrutura da tabela.
- Páginas gravadas antes desta decisão têm `desenho = 0`. Para reclassificá-las, use
  `manage.py reextrair` (o arquivo original fica guardado e o tribunal não é consultado).
