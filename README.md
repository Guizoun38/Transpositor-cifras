# Cifra Pronta (antigo Transpositor de Cifras)

Link da App: https://transpositor-cifras.streamlit.app/

Aplicação Streamlit para transpor cifras em Word e PDF e converter entre acordes e Nashville Number System. A V2 preserva os comportamentos da V1 e separa a lógica musical do processamento de documentos e da interface.

## Funcionalidades

- Acordes → acordes, acordes → Nashville e Nashville → acordes.
- Extensões, acidentes e inversões (`Bbm7`, `Ebsus4`, `Eb/G`, `b7`, `5/7`).
- Processamento de corpo, tabelas, cabeçalhos e rodapés do Word por `run.text`.
- PDFs com texto selecionável, preservando páginas e conteúdo não musical.
- Deteção conservadora para proteger letras, secções, BPM e compasso.
- Acordes na mesma linha da secção (`[Intro] G D Em C`), `Tom: G`, repetição de compasso `%` e compassos colados (`Dm///`).
- O original nunca é alterado; é sempre produzida uma nova cópia.

## Criar e padronizar cifras

- **Criar cifra**: cola-se a letra com os acordes por cima (pode ser o texto copiado do Cifra Club; a tablatura e os créditos saem sozinhos). O link da música é obrigatório. A app divide em blocos (`[Verso 1]`, `[Pré-Refrão]`, `[Refrão] 2x`…), aplica o padrão do grupo e cria um Word para cada pessoa que canta, já no tom dela.
- **Padronizar Word**: carrega-se uma cifra antiga do grupo e a app refaz o Word no padrão, podendo gerar também outros tons.
- O Word é feito a partir de `assets/modelo_cifra.docx`, tirado das cifras do Gui (estilos Título, Notas, Letra, Indicacoes e Nota Rodape). A4, duas colunas, uma só página. Acordes e letra a 10 pt; só encolhem até 9 pt se for preciso, e a app avisa se mesmo assim não couber.
- Nomes de blocos do padrão (os da MultiTracks): Intro, Verso, Pré-Refrão, Refrão, Pós-Refrão, Ponte, Interlúdio, Instrumental, Solo, Turnaround, Vamp, Tag, Rap e Final. Um nome fora da lista ou corrigido é avisado no ecrã.
- Sem nomes de blocos no texto, a app separa pelas linhas em branco e adivinha: só acordes no início = Intro, no fim = Final, a meio = Turnaround/Interlúdio/Instrumental; a letra que mais se repete = Refrão; a que vem antes dele = Pré-Refrão; letra nova depois do 2.º refrão = Ponte; o resto = Verso.
- Só com alguns nomes no texto (ex.: só `[Intro]`), esses ficam e o resto separa-se da mesma maneira. Uma cifra com os nomes todos pode ter linhas em branco dentro de um bloco.
- Os tabs usados para alinhar os acordes mantêm-se.
- Um bloco igual a um anterior (mesma letra e mesmos acordes) fica só com o título (ex.: `[Refrão] 2x`). Se a letra ou os acordes mudam, a app numera: `Verso 1`, `Verso 2`, `Refrão 1`, `Refrão 2`. Se só há uma versão, fica sem número.
- `Am7?` marca um acorde por confirmar: a app avisa no ecrã, mas o Word sai sem marcas.
- Por agora as anotações de dinâmica (texto entre parênteses) não entram no Word. Quando entrarem, usam a letra e a cor roxa da legenda do rodapé, no bloco a que se referem.

## Arquitetura

```text
domain/          modelos, regras musicais e erros
application/     pedidos, portas e casos de uso
infrastructure/  processadores DOCX e PDF
presentation/    interface Streamlit
tests/           testes unitários, sintéticos e fixtures reais
```

## Instalação e execução

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
python -m streamlit run app.py
```

Para desenvolvimento e testes, instale `requirements-dev.txt` em vez de
`requirements.txt`.

## Publicação na internet

A aplicação está preparada para o Streamlit Community Cloud. Para manter os
documentos de teste protegidos, recomenda-se um repositório GitHub privado e a
aplicação Streamlit configurada como pública.

1. Criar um repositório privado no GitHub e enviar este projeto.
2. Aceder a <https://share.streamlit.io> e entrar com a conta GitHub.
3. Selecionar **Create app** e indicar o repositório, a branch e `app.py`.
4. Em **Advanced settings**, selecionar Python 3.12.
5. Após publicar, abrir **Share** e escolher **Make this app public**.
6. Partilhar o endereço permanente `https://...streamlit.app`.

O servidor recebe os ficheiros enviados pelo navegador para os processar em
memória. Não envie documentos confidenciais para uma instalação pública sem
avaliar previamente os requisitos de privacidade da organização.

Exemplos: `Ab Eb Fm Db` de Ab para C produz `C G Am F`; em Nashville produz `1 5 6m 4`. `19 5sus4 2m7 4` em C produz `C9 Gsus4 Dm7 F`.

## Limitações

O Word pode dividir texto entre runs; a aplicação faz substituições localizadas e mantém a formatação do primeiro run afetado. Substituições ambíguas devem ser revistas.

PDF é menos editável: só são suportados PDFs com texto selecionável, sem OCR. A fonte original pode não estar disponível, acordes maiores podem sofrer pequenos desalinhamentos e o resultado deve ser revisto. As páginas não são rasterizadas.

Os testes de integração criam documentos DOCX e PDF sintéticos em memória, sem
publicar documentos reais no repositório.

### Mapa da música e mudança de coluna

- O cabeçalho do Word traz o **Mapa** (ex.: `Intro 1x · Verso 1 · Refrão · Interlúdio · Ponte 2x`), como no QMe.
- A app escolhe a melhor altura para passar à coluna 2: dá pontos a cada sítio possível, preferindo a coluna 1
  cheia a cerca de 75–80% e o início de uma segunda parte (Interlúdio, Instrumental, Solo, Ponte, Vamp) depois de um refrão.
  Se tudo cabe na coluna 1, não força a mudança.
- Aprende com os exemplos em `assets/mudancas_de_coluna.json` (tirados das cifras do Gui). No separador
  "Padronizar Word", a app mostra onde o Word carregado muda de coluna; esse exemplo pode ser juntado ao ficheiro.

### Melhorias de 18/12 (tarde)

- O título e o autor que o Cifra Club põe no topo já não viram "Verso 1".
- Se só houver um nome (artista ou autor), sai no cabeçalho como Artista/Banda.
- As cifras criadas descarregam-se em acordes, em números do Nashville ou nos dois.
- O tom dos acordes colados é adivinhado pelos próprios acordes (antes vinha sempre "C", e uma cifra em A saía em F#).
- "Refrão Final" que é o refrão duas vezes fica `[Refrão] 2x`; um verso novo, com outros acordes, depois de dois refrões passa a Ponte (como dúvida).
- Um bloco escrito só com compassos, quando já apareceu com letra, fica só o título.
- Acordes entre parênteses ficam no Word. Espaços invisíveis do Word são limpos.
- Um Word com várias músicas (uma por secção) dá um Word por música.
- A app passou a chamar-se **Cifra Pronta**.

### Evento (juntar cifras)

No separador **Evento**: largam-se as cifras em Word, escolhe-se a ordem (coluna Ordem), a data (vem o próximo
domingo), o nome do evento (ex.: CD) e o formato: acordes (`_AA`), números do Nashville (`_NN`) ou os dois.
A app junta tudo num Word, cada cifra numa página com o seu cabeçalho: `AAAA-MM-DD_CD_AA.docx`.

## Word e PDF, e Bpm automático

- Tudo o que se descarrega vem em Word e em PDF. O PDF é feito com o LibreOffice, instalado no site pelo `packages.txt`.
- Na criação de cifras, o Bpm é procurado sozinho na API gratuita do [GetSongBPM](https://getsongbpm.com) quando se escreve o nome da música. Precisa da chave `GETSONGBPM_API_KEY` nos segredos da app (Streamlit Cloud → Settings → Secrets). Sem chave, ou se não encontrar, aparece um link para procurar o Bpm na MultiTracks.

## Setlist do evento (cifras do grupo)

- De hora a hora, o robô do GitHub (`atualizar-excel.yml`) junta as cifras da pasta Cifras Acordes num pacote trancado com a palavra do grupo (segredo `CHAVE_CIFRAS`) e põe-no na release `cifras-dados`.
- No separador "Setlist do evento", o ministro escreve a palavra do grupo, escolhe as músicas, a ordem, quem canta e o tom. Se mudar o tom, o site transpõe a cifra. Sai um Word e um PDF do evento.
- Sem a palavra, o pacote não se lê. Se `CHAVE_CIFRAS` estiver também nos segredos do Streamlit, o site não a pede.

## Live (página para tocar)

- <https://guizoun38.github.io/Transpositor-cifras/>: site parado no GitHub Pages (pasta `live/`), com a biblioteca toda e as setlists por data. Não adormece e abre sem internet depois da primeira visita.
- `live.yml` publica-o quando há cifras novas, uma setlist nova ou a página muda. Os dados vão trancados com a palavra do grupo.
- No separador "Setlist do evento", "Guardar no Live" envia a setlist (trancada) ao robô `setlist-live.yml`, que a guarda na release `cifras-dados` e volta a publicar. Precisa de `LIVE_TOKEN` nos segredos do Streamlit: uma chave do GitHub só para este repositório e só com a permissão Actions (Read and write). Sem ela, os botões não aparecem.

## Editar cifra (página do Word no site)

- Carrega-se um Word e ele aparece como página: colunas, cabeçalho, rodapé e acordes no sítio. Edita-se ali e descarrega-se em Word e PDF.
- `infrastructure/docx_editor.py` transforma o Word numa lista simples de parágrafos (`open_for_editing`) e grava as alterações por cima do original (`save_edited`): o que não foi mexido fica igual byte a byte no `document.xml`.
- `presentation/editor_cifra/` é o editor (HTML e JavaScript sem dependências). A letra vai dentro de `letra.css` (Carlito reduzida, licença OFL).
- Ao corrigir a letra, os acordes por cima acompanham a sílaba. O "Mapa" do cabeçalho segue os blocos, se já estava certo com eles.
- Só aceita Word: o PDF não guarda estilos nem tabulações.
