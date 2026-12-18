"""O aspeto do site: estilo "Palco moderno" em versão clara (roxo-coral, como as luzes de palco)."""

CSS = """
<style>
:root { --cp-violet: #8B4FE0; --cp-coral: #FF6F61; --cp-grad: linear-gradient(90deg, #8B4FE0, #FF6F61);
        --cp-muted: #7A7287; --cp-line: #E6E0EF; }
.stApp {
  background:
    radial-gradient(700px 360px at 0% -5%, rgba(139, 79, 224, .13), transparent 70%),
    radial-gradient(600px 320px at 100% 0%, rgba(255, 111, 97, .10), transparent 70%),
    #FBFAFD;
}
.block-container { max-width: 880px; padding-top: 4.6rem; }
[data-testid="stHeader"] { background: transparent; }
.cp-hero { margin: 0 0 1.4rem; }
.cp-eyebrow { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .16em;
              text-transform: uppercase; color: var(--cp-muted); display: flex; align-items: center; gap: .5rem; }
.cp-eyebrow .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--cp-grad); display: inline-block; }
.cp-hero h1 { font-family: 'Space Grotesk', sans-serif; font-weight: 700; letter-spacing: -.02em;
              font-size: clamp(2.6rem, 7vw, 4rem); line-height: 1.02; margin: .45rem 0 .5rem; padding: 0; color: #1E1A26; }
.cp-hero h1 .grad { background: var(--cp-grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.cp-hero p { color: var(--cp-muted); font-size: 1.05rem; margin: 0; }
.cp-hero p b { color: #1E1A26; font-weight: 600; }
/* Separadores em forma de pílula */
.stTabs [role="tablist"] { gap: .45rem; border-bottom: none; overflow-x: auto; scrollbar-width: none; padding: 2px; }
.stTabs [role="tablist"]::-webkit-scrollbar { display: none; }
.stTabs [data-testid="stTab"] { border: 1px solid var(--cp-line); border-radius: 999px; padding: .45rem 1rem;
                                background: rgba(255, 255, 255, .75); white-space: nowrap; height: auto; }
.stTabs [data-testid="stTab"] p { font-weight: 600; font-size: .92rem; color: var(--cp-muted); }
.stTabs [data-testid="stTab"][aria-selected="true"] { background: var(--cp-grad); border-color: transparent; }
.stTabs [data-testid="stTab"][aria-selected="true"] p { color: #fff; }
.stTabs .react-aria-SelectionIndicator { display: none; }
.stTabs [data-testid="stTabPanel"] { background: rgba(255, 255, 255, .8); border: 1px solid var(--cp-line);
                                     border-radius: 20px; padding: 1.3rem 1.4rem; margin-top: .8rem;
                                     box-shadow: 0 12px 40px rgba(139, 79, 224, .07); }
/* Botões principais com o degradê */
[data-testid="stBaseButton-primary"] { background: var(--cp-grad); border: none; font-weight: 700;
                                       box-shadow: 0 6px 18px rgba(139, 79, 224, .25); }
[data-testid="stBaseButton-primary"]:hover { filter: brightness(1.05); border: none; }
[data-testid="stDownloadButton"] button { font-weight: 600; }
/* Telemóvel */
@media (max-width: 640px) {
  .block-container { padding: 3.6rem .9rem 3rem; }
  .stTabs [data-testid="stTabPanel"] { padding: 1rem .9rem; border-radius: 16px; }
  .cp-hero p { font-size: .95rem; }
}
</style>
"""

HERO = """
<div class="cp-hero">
  <div class="cp-eyebrow"><span class="dot"></span>Ativa · Ministério de Louvor</div>
  <h1>Cifra <span class="grad">Pronta</span></h1>
  <p><b>Vamos criar a cifra de domingo.</b> Cria, arruma em blocos e transpõe as cifras do grupo, numa só página.</p>
</div>
"""
