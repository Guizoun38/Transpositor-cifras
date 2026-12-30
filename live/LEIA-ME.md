# Cifra Pronta Live

Página para tocar (telemóvel e tablet): setlists por data e a biblioteca toda. É um site parado (sem servidor), no
GitHub Pages, por isso não adormece e abre sem internet depois da primeira visita.

- `index.html`: a página toda. `sw.js`: guarda a página no aparelho. Os tipos de letra em `fonts/` são livres (OFL).
- `dados.bin` não está aqui: é feito por `ferramentas/publicar_live.py` a partir do pacote trancado das cifras
  (`cifras.bin`) e das setlists, e vai trancado com a palavra do grupo.
- `.github/workflows/live.yml` publica; `.github/workflows/setlist-live.yml` recebe uma setlist do Arranjo.
