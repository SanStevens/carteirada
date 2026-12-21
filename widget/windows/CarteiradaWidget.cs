// Carteirada na bandeja e na área de trabalho do Windows.
// O instalar.ps1 compila este arquivo com o compilador que já vem no Windows (.NET Framework) e o WebView2
// (o motor do Edge, que já vem no Windows 10 e 11). Escrito em C# 5: é o que esse compilador aceita.
//
// Bandeja: ícone com a variação do dia no tooltip; passar o mouse ou clicar abre o painel; botão direito: menu.
// Área de trabalho: o widget (pequeno, médio ou grande) fica atrás das janelas; segura a alça e arrasta;
// com o mouse em cima, cresce para o painel completo.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace Carteirada
{
    static class Programa
    {
        public const string WIDGET = "http://127.0.0.1:8766";
        public static string Pasta = Path.GetDirectoryName(Application.ExecutablePath);
        public static JavaScriptSerializer Json = new JavaScriptSerializer();

        [STAThread]
        static void Main()
        {
            bool novo;
            using (var trava = new Mutex(true, "Carteirada.Widget", out novo))
            {
                if (!novo)   // já está aberto (clicou no menu Iniciar de novo): pede para o que está rodando abrir o painel
                {
                    try { EventWaitHandle.OpenExisting(Bandeja.SINAL).Set(); } catch { }
                    return;
                }
                try { Win.SetProcessDPIAware(); } catch { }   // nítido em tela com escala (125%, 150%)
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.ThreadException += delegate(object s, ThreadExceptionEventArgs e) { Registrar("erro: " + e.Exception); };
                try { Application.Run(new Bandeja()); }
                catch (Exception e) { Registrar("erro fatal: " + e); }
            }
        }

        public static void Registrar(string msg)
        {
            try { File.AppendAllText(Path.Combine(Pasta, "widget.log"), DateTime.Now.ToString("s") + " " + msg + Environment.NewLine); }
            catch { }
        }

        // pedido ao controle (127.0.0.1:8766). POST leva o cabeçalho que o controle exige.
        public static Dictionary<string, object> Pedir(string rota, string metodo, string corpo)
        {
            try
            {
                var req = (HttpWebRequest)WebRequest.Create(WIDGET + rota);
                req.Method = metodo ?? "GET";
                req.Timeout = 3000;
                req.Proxy = null;
                if (req.Method == "POST")
                {
                    req.Headers["X-Carteirada"] = "widget";
                    req.ContentType = "application/json";
                    var b = Encoding.UTF8.GetBytes(corpo ?? "{}");
                    req.ContentLength = b.Length;
                    using (var s = req.GetRequestStream()) s.Write(b, 0, b.Length);
                }
                using (var r = (HttpWebResponse)req.GetResponse())
                using (var leitor = new StreamReader(r.GetResponseStream(), Encoding.UTF8))
                    return Json.Deserialize<Dictionary<string, object>>(leitor.ReadToEnd());
            }
            catch { return null; }
        }

        public static string Texto(Dictionary<string, object> d, string k)
        {
            object v;
            return d != null && d.TryGetValue(k, out v) && v != null ? Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture) : null;
        }
    }

    // ---------------------------------------------------------------- funções do Windows que o .NET não expõe
    static class Win
    {
        [DllImport("user32.dll")] public static extern bool ReleaseCapture();
        [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
        [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr depois, int x, int y, int cx, int cy, uint flags);
        [DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(IntPtr h, int attr, ref int valor, int tamanho);
        [DllImport("user32.dll")] public static extern bool DestroyIcon(IntPtr h);
        [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
        [DllImport("gdi32.dll")] public static extern IntPtr CreateRoundRectRgn(int x1, int y1, int x2, int y2, int w, int h);
        [DllImport("user32.dll")] public static extern int SetWindowRgn(IntPtr h, IntPtr rgn, bool redesenhar);

        // medidas da página (px de CSS) em pixels da tela: o WebView2 já amplia o conteúdo pela escala do Windows
        static float escala;
        public static int E(int px)
        {
            if (escala == 0) using (var g = Graphics.FromHwnd(IntPtr.Zero)) escala = g.DpiX / 96f;
            return (int)Math.Round(px * escala);
        }
        public static Size E(Size s) { return new Size(E(s.Width), E(s.Height)); }
        public static readonly IntPtr FUNDO = new IntPtr(1);   // HWND_BOTTOM
        public const uint SEM_TAMANHO = 0x0001, SEM_LUGAR = 0x0002, SEM_ATIVAR = 0x0010;

        // cantos arredondados do Windows 11 (no 10 a chamada não faz nada)
        public static void Arredondar(IntPtr h)
        {
            int redondo = 2;
            try { DwmSetWindowAttribute(h, 33, ref redondo, 4); } catch { }
        }
    }

    // ---------------------------------------------------------------- janela com a página do widget
    class Janela : Form
    {
        public WebView2 Web;
        public bool Pronta;
        public event Action<string> Mensagem;
        readonly bool fundo;
        string url;

        public Janela(bool fundoDaMesa)
        {
            fundo = fundoDaMesa;
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            BackColor = Color.FromArgb(233, 236, 240);
            TopMost = !fundo;
            Web = new WebView2();
            Web.Dock = DockStyle.Fill;
            Web.DefaultBackgroundColor = BackColor;
            Controls.Add(Web);
            Web.CoreWebView2InitializationCompleted += delegate(object s, CoreWebView2InitializationCompletedEventArgs e)
            {
                if (!e.IsSuccess) { Programa.Registrar("WebView2 não abriu: " + e.InitializationException); return; }
                var c = Web.CoreWebView2.Settings;
                c.UserAgent = c.UserAgent + " CarteiradaWidget/1 (Windows)";   // a página sabe que está dentro do app
                c.AreDefaultContextMenusEnabled = false;
                c.AreDevToolsEnabled = false;
                c.IsZoomControlEnabled = false;
                c.IsStatusBarEnabled = false;
                Web.CoreWebView2.WebMessageReceived += delegate(object s2, CoreWebView2WebMessageReceivedEventArgs m)
                {
                    string txt = null;
                    try { txt = m.TryGetWebMessageAsString(); } catch { }
                    if (txt != null && Mensagem != null) Mensagem(txt);
                };
                Pronta = true;
                if (url != null) Web.CoreWebView2.Navigate(url);
            };
            var dados = Path.Combine(Programa.Pasta, "WebView2");
            var amb = CoreWebView2Environment.CreateAsync(null, dados, null);
            amb.ContinueWith(delegate(System.Threading.Tasks.Task<CoreWebView2Environment> t)
            {
                if (t.Exception != null) { Programa.Registrar("WebView2: " + t.Exception); return; }
                BeginInvoke((Action)delegate { Web.EnsureCoreWebView2Async(t.Result); });
            });
        }

        public void Abrir(string endereco)
        {
            url = endereco;
            if (Pronta) Web.CoreWebView2.Navigate(endereco);
        }

        public void Js(string codigo)
        {
            if (Pronta) Web.CoreWebView2.ExecuteScriptAsync(codigo);
        }

        // não rouba o foco de quem está usando outro app; fora do Alt+Tab
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams
        {
            get { var p = base.CreateParams; p.ExStyle |= 0x80; return p; }   // WS_EX_TOOLWINDOW
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            Win.Arredondar(Handle);
            Recortar();
        }

        // os mesmos cantos de 22 px do cartão da página (o Windows 10 não arredonda janela sozinho)
        protected override void OnSizeChanged(EventArgs e) { base.OnSizeChanged(e); Recortar(); }
        void Recortar()
        {
            if (!IsHandleCreated) return;
            int d = Win.E(44);
            Win.SetWindowRgn(Handle, Win.CreateRoundRectRgn(0, 0, Width + 1, Height + 1, d, d), true);   // a janela fica dona da região
        }

        // o widget da mesa fica sempre atrás das janelas
        public void ParaOFundo()
        {
            if (fundo && IsHandleCreated) Win.SetWindowPos(Handle, Win.FUNDO, 0, 0, 0, 0, Win.SEM_TAMANHO | Win.SEM_LUGAR | Win.SEM_ATIVAR);
        }
        protected override void OnActivated(EventArgs e) { base.OnActivated(e); if (fundo) ParaOFundo(); }

        // arrastar pela alça da página: o Windows move a janela como se fosse a barra de título
        public void Arrastar()
        {
            Win.ReleaseCapture();
            Win.SendMessage(Handle, 0xA1, new IntPtr(2), IntPtr.Zero);   // WM_NCLBUTTONDOWN, HTCAPTION
        }
    }

    // ---------------------------------------------------------------- o app: bandeja, painel e widget da mesa
    class Bandeja : ApplicationContext
    {
        readonly NotifyIcon icone = new NotifyIcon();
        readonly Icon base16;
        Janela painel, mesa;
        string mesaTam = "desligado";
        bool painelPorMouse, expandido, emMovimento, esperaSair;
        Rectangle mesaBase;
        Point ultimoNoIcone;
        DateTime mouseNoIcone = DateTime.MinValue, iconeDesde = DateTime.MinValue, painelForaDesde = DateTime.MinValue, escondidoEm = DateTime.MinValue,
                 mesaDentroDesde = DateTime.MinValue, mesaForaDesde = DateTime.MinValue;
        Dictionary<string, object> config = new Dictionary<string, object>(), titulo;
        Process controle;
        readonly System.Windows.Forms.Timer tique = new System.Windows.Forms.Timer(), mouse = new System.Windows.Forms.Timer();

        static readonly Dictionary<string, Size> TAMANHOS = new Dictionary<string, Size> {
            { "p", new Size(164, 164) }, { "m", new Size(344, 164) }, { "g", new Size(344, 344) } };
        static readonly Dictionary<string, string> PAGINA = new Dictionary<string, string> { { "p", "p" }, { "m", "m" }, { "g", "l" } };
        static readonly Size CRESCIDO = new Size(344, 760), PAINEL = new Size(344, 720);

        public const string SINAL = "Carteirada.Widget.Abrir";
        readonly Control ponte = new Control();   // traz para a linha da tela o pedido que chega de outra cópia

        public Bandeja()
        {
            ponte.CreateControl();
            var sinal = new EventWaitHandle(false, EventResetMode.AutoReset, SINAL);
            var escuta = new Thread(delegate()
            {
                while (true) { sinal.WaitOne(); try { ponte.BeginInvoke((Action)delegate { AbrirPainel(false); }); } catch { } }
            });
            escuta.IsBackground = true;
            escuta.Start();

            var arq = Path.Combine(Programa.Pasta, "icone.ico");
            base16 = File.Exists(arq) ? new Icon(arq, 16, 16) : SystemIcons.Application;
            icone.Icon = base16;
            icone.Text = "Carteirada";
            icone.Visible = true;
            icone.MouseClick += delegate(object s, MouseEventArgs e)
            {
                if (e.Button != MouseButtons.Left) return;
                if ((DateTime.Now - escondidoEm).TotalMilliseconds < 300) return;   // o clique que tirou o foco já fechou o painel
                AbrirPainel(false);
            };
            icone.MouseMove += delegate { mouseNoIcone = DateTime.Now; ultimoNoIcone = Cursor.Position; };
            icone.ContextMenuStrip = new ContextMenuStrip();
            icone.ContextMenuStrip.Opening += delegate { MontarMenu(); };
            icone.BalloonTipClicked += delegate { AbrirPainel(false); };

            LigarControle();
            tique.Interval = 15000;
            tique.Tick += delegate { Tique(); };
            tique.Start();
            mouse.Interval = 100;   // a bandeja não avisa quando o mouse sai: confere aqui (custo desprezível no .NET)
            mouse.Tick += delegate { VigiarMouse(); };
            mouse.Start();
            var primeiro = new System.Windows.Forms.Timer { Interval = 1500 };
            primeiro.Tick += delegate { primeiro.Stop(); Tique(); };
            primeiro.Start();
        }

        // o controle (Python) roda junto, sem janela
        void LigarControle()
        {
            if (Programa.Pedir("/api/fase", "GET", null) != null) return;
            try
            {
                var cfg = Programa.Json.Deserialize<Dictionary<string, object>>(File.ReadAllText(Path.Combine(Programa.Pasta, "config.json")));
                var info = new ProcessStartInfo(Programa.Texto(cfg, "python"), "\"" + Programa.Texto(cfg, "controle") + "\"");
                info.UseShellExecute = false;
                info.CreateNoWindow = true;
                object env;
                if (cfg.TryGetValue("env", out env) && env is Dictionary<string, object>)
                    foreach (var kv in (Dictionary<string, object>)env) info.EnvironmentVariables[kv.Key] = Convert.ToString(kv.Value);
                controle = Process.Start(info);
            }
            catch (Exception e) { Programa.Registrar("controle não ligou: " + e.Message); }
        }

        void Tique()
        {
            titulo = Programa.Pedir("/api/titulo", "GET", null);
            PintarIcone();
            var c = Programa.Pedir("/api/config", "GET", null);
            if (c != null) AplicarOpcoes(c);
            var av = Programa.Pedir("/api/avisos", "POST", "{}");
            object lista;
            if (av != null && av.TryGetValue("avisos", out lista) && lista is System.Collections.ArrayList)
                foreach (var a in (System.Collections.ArrayList)lista)
                {
                    var d = a as Dictionary<string, object>;
                    if (d == null) continue;
                    icone.ShowBalloonTip(8000, Programa.Texto(d, "titulo"), Programa.Texto(d, "texto"), ToolTipIcon.None);
                    break;   // um por vez: o Windows mostra só o último
                }
            if (mesa != null && !expandido) mesa.ParaOFundo();
        }

        // ícone: o símbolo com um ponto verde (alta) ou vermelho (queda); o tooltip leva a variação
        void PintarIcone()
        {
            string fase = Programa.Texto(titulo, "fase") ?? "desligado", texto = Programa.Texto(titulo, "texto") ?? "—";
            string direcao = Programa.Texto(titulo, "direcao") ?? "neutro";
            bool aoVivo = Programa.Texto(titulo, "ao_vivo") == "True";
            string barra = Programa.Texto(titulo, "barra") ?? texto;
            string dica = fase == "ligado" ? "Carteirada · " + (Programa.Texto(titulo, "modo") == "renda" ? barra : texto + " hoje") : fase == "desligado" ? "Carteirada desligado" + (texto != "—" ? " · último " + texto : "") : "Carteirada " + fase + "…";
            icone.Text = dica.Length > 63 ? dica.Substring(0, 63) : dica;
            using (var bmp = new Bitmap(16, 16))
            {
                using (var g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.DrawIcon(base16, new Rectangle(0, 0, 16, 16));
                    if (fase == "ligado" && direcao != "neutro")
                    {
                        var cor = !aoVivo ? Color.Gray : direcao == "alta" ? Color.FromArgb(19, 153, 90) : Color.FromArgb(214, 64, 47);
                        g.FillEllipse(Brushes.White, 9, 9, 7, 7);
                        using (var b = new SolidBrush(cor)) g.FillEllipse(b, 10, 10, 5, 5);
                    }
                }
                var h = bmp.GetHicon();
                var antigo = icone.Icon;
                icone.Icon = (Icon)Icon.FromHandle(h).Clone();
                Win.DestroyIcon(h);
                if (antigo != null && antigo != base16) antigo.Dispose();
            }
        }

        void MontarMenu()
        {
            var m = icone.ContextMenuStrip;
            m.Items.Clear();
            var fase = Programa.Texto(titulo, "fase") ?? "desligado";
            var st = m.Items.Add(fase == "ligado" ? "● Carteirada ligado" : fase == "desligado" ? "○ Carteirada desligado" : "◌ " + fase + "…");
            st.Enabled = false;
            m.Items.Add(new ToolStripSeparator());
            if (fase == "ligado") m.Items.Add("Desligar o Carteirada", null, delegate { Programa.Pedir("/api/desligar", "POST", "{}"); Tique(); });
            if (fase == "desligado") m.Items.Add("Ligar o Carteirada", null, delegate { Programa.Pedir("/api/ligar", "POST", "{}"); Tique(); });
            m.Items.Add("Abrir o Carteirada", null, delegate { Programa.Pedir("/api/abrir", "POST", "{}"); });
            m.Items.Add("Mostrar o painel", null, delegate { AbrirPainel(false); });
            m.Items.Add("Opções do widget…", null, delegate {
                AbrirPainel(false);
                painel.Js("setTimeout(function(){var b=document.querySelector('[data-acao=opcoes]');b&&b.click();},350)");
            });
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("Fechar o widget", null, delegate { Sair(); });
        }

        // ------------------------------------------------------------ painel da bandeja
        void AbrirPainel(bool peloMouse)
        {
            if (painel != null && painel.Visible)
            {
                if (painelPorMouse && !peloMouse) { painelPorMouse = false; painel.Activate(); return; }   // aberto pelo mouse: o clique fixa
                painel.Hide();
                esperaSair = true;   // fechou no clique: só reabre pelo mouse depois de sair do ícone
                return;
            }
            if (painel == null)
            {
                painel = new Janela(false);
                painel.Size = Win.E(PAINEL);
                painel.Deactivate += delegate { if (!painelPorMouse) { painel.Hide(); escondidoEm = DateTime.Now; } };
                painel.Mensagem += delegate(string m)
                {
                    if (m == "toque") { painelPorMouse = false; return; }
                    int h;
                    if (m.StartsWith("altura:") && int.TryParse(m.Substring(7), out h))   // o painel cabe no que tem
                    {
                        var tela = Screen.FromControl(painel).WorkingArea;
                        int alto = Math.Max(Win.E(260), Math.Min(Win.E(Math.Min(h, PAINEL.Height)), tela.Height - Win.E(24)));
                        int baixo = painel.Bottom;   // preso pela base, junto da bandeja
                        painel.Bounds = new Rectangle(painel.Left, baixo - alto, painel.Width, alto);
                    }
                };
                painel.Abrir(Programa.WIDGET + "/?tam=g");
            }
            else painel.Js("window.aoAbrir && aoAbrir()");
            var area = Screen.FromPoint(Cursor.Position).WorkingArea;   // acima da bandeja, no canto da barra de tarefas
            var tam = painel.Size;
            int folga = Win.E(12);
            painel.Location = new Point(Math.Min(Cursor.Position.X - tam.Width / 2, area.Right - tam.Width - folga), area.Bottom - tam.Height - folga);
            painel.Left = Math.Max(area.Left + folga, painel.Left);
            painelPorMouse = peloMouse;
            painel.Show();
            if (!peloMouse) painel.Activate();
        }

        // ------------------------------------------------------------ widget da área de trabalho
        void AbrirMesa(string tam)
        {
            FecharMesa();
            var t = Win.E(TAMANHOS[tam]);
            mesa = new Janela(true);
            mesa.Size = t;
            var area = Screen.PrimaryScreen.WorkingArea;
            int x = area.Left + Win.E(24), y = area.Top + Win.E(24);
            object vx, vy;
            if (config.TryGetValue("mesa_x", out vx) && vx != null && config.TryGetValue("mesa_y", out vy) && vy != null)
            {
                x = Convert.ToInt32(vx); y = Convert.ToInt32(vy);
            }
            x = Math.Max(area.Left, Math.Min(x, area.Right - t.Width));   // monitor trocado: não some da tela
            y = Math.Max(area.Top, Math.Min(y, area.Bottom - t.Height));
            mesa.Location = new Point(x, y);
            mesa.Mensagem += delegate(string m)
            {
                if (m != "arrastar") return;
                emMovimento = true;
                mesa.Arrastar();   // volta quando a pessoa solta o botão
                emMovimento = false;
                var p = mesa.Location;
                if (expandido) mesaBase.Location = p;
                Programa.Pedir("/api/config", "POST", "{\"mesa_x\":" + p.X + ",\"mesa_y\":" + p.Y + "}");
            };
            mesa.Abrir(Programa.WIDGET + "/?mesa=1&tam=" + PAGINA[tam]);
            mesa.Show();
            mesa.ParaOFundo();
            mesaTam = tam;
        }

        void FecharMesa()
        {
            if (mesa != null) { mesa.Close(); mesa.Dispose(); }
            mesa = null; mesaTam = "desligado"; expandido = false;
        }

        // cresce preso pelo canto de cima, com a curva da gaveta (rápido no começo, assenta suave)
        void Expandir(bool sim)
        {
            if (mesa == null || expandido == sim) return;
            expandido = sim;
            var area = Screen.FromControl(mesa).WorkingArea;
            Rectangle de = mesa.Bounds, para;
            if (sim)
            {
                mesaBase = mesa.Bounds;
                var cresce = Win.E(CRESCIDO);
                int h = Math.Min(cresce.Height, area.Height - Win.E(16));
                int y = Math.Max(area.Top, Math.Min(mesaBase.Top, area.Bottom - h));
                para = new Rectangle(Math.Min(mesaBase.Left, area.Right - cresce.Width), y, cresce.Width, h);
                mesa.TopMost = true;   // crescido fica por cima enquanto o mouse está nele
                mesa.Js("window.mudarTam && mudarTam('g')");
            }
            else para = mesaBase;
            int passos = sim ? 14 : 10, i = 0;
            var anima = new System.Windows.Forms.Timer { Interval = 16 };
            anima.Tick += delegate
            {
                i++;
                double t = (double)i / passos, k = sim ? 1 - Math.Pow(1 - t, 3) : (t < .5 ? 4 * t * t * t : 1 - Math.Pow(-2 * t + 2, 3) / 2);
                if (mesa == null) { anima.Stop(); return; }
                mesa.Bounds = new Rectangle((int)(de.X + (para.X - de.X) * k), (int)(de.Y + (para.Y - de.Y) * k),
                                            (int)(de.Width + (para.Width - de.Width) * k), (int)(de.Height + (para.Height - de.Height) * k));
                if (i < passos) return;
                anima.Stop();
                anima.Dispose();
                if (!sim && !expandido)
                {
                    mesa.TopMost = false;
                    mesa.Js("window.mudarTam && mudarTam('" + PAGINA[mesaTam] + "')");
                    mesa.ParaOFundo();
                }
            };
            anima.Start();
        }

        void VigiarMouse()
        {
            if (Programa.Texto(config, "passar") == "clique") return;
            var agora = DateTime.Now;
            // bandeja: o Windows só avisa quando o mouse se mexe sobre o ícone, nunca quando sai.
            // O mouse está no ícone enquanto o cursor continua onde o último movimento sobre ele foi visto.
            bool noIcone = mouseNoIcone != DateTime.MinValue && (agora - mouseNoIcone).TotalSeconds < 30 &&
                           Math.Abs(Cursor.Position.X - ultimoNoIcone.X) <= 10 && Math.Abs(Cursor.Position.Y - ultimoNoIcone.Y) <= 10;
            if (!noIcone) esperaSair = false;
            bool aberto = painel != null && painel.Visible;
            if (!aberto)
            {
                if (noIcone && !esperaSair)
                {
                    if (iconeDesde == DateTime.MinValue) iconeDesde = agora;
                    if ((agora - iconeDesde).TotalMilliseconds > 250) { AbrirPainel(true); iconeDesde = DateTime.MinValue; }
                }
                else iconeDesde = DateTime.MinValue;
            }
            else if (painelPorMouse)
            {
                if (noIcone || painel.Bounds.Contains(Cursor.Position)) painelForaDesde = DateTime.MinValue;
                else
                {
                    if (painelForaDesde == DateTime.MinValue) painelForaDesde = agora;
                    if ((agora - painelForaDesde).TotalMilliseconds > 500) { painel.Hide(); painelPorMouse = false; painelForaDesde = DateTime.MinValue; }
                }
            }
            // widget da mesa: parado em cima, cresce; saiu, volta
            if (mesa == null || emMovimento) return;
            bool sobre = mesa.Bounds.Contains(Cursor.Position) && (Control.MouseButtons & MouseButtons.Left) == 0;
            if (sobre)
            {
                mesaForaDesde = DateTime.MinValue;
                if (mesaDentroDesde == DateTime.MinValue) mesaDentroDesde = agora;
                if (!expandido && (agora - mesaDentroDesde).TotalMilliseconds > 280) Expandir(true);
            }
            else
            {
                mesaDentroDesde = DateTime.MinValue;
                if (!expandido) return;
                if (mesaForaDesde == DateTime.MinValue) mesaForaDesde = agora;
                if ((agora - mesaForaDesde).TotalMilliseconds > 450) Expandir(false);
            }
        }

        // as opções marcadas no painel valem aqui: bandeja, área de trabalho
        void AplicarOpcoes(Dictionary<string, object> c)
        {
            var antes = config;
            config = c;
            string m = Programa.Texto(c, "mesa") ?? "desligado";
            icone.Visible = Programa.Texto(c, "barra") != "False" || m == "desligado";   // nunca some tudo
            if (m == "desligado") { if (mesa != null) FecharMesa(); }
            else if (m != mesaTam && TAMANHOS.ContainsKey(m)) AbrirMesa(m);
            if (Programa.Texto(antes, "tema") != Programa.Texto(c, "tema") || Programa.Texto(antes, "valores") != Programa.Texto(c, "valores"))
            {
                const string js = "window.lerConfig && lerConfig().then(function(){ window.ultimo && pintar(ultimo); })";
                if (painel != null) painel.Js(js);
                if (mesa != null) mesa.Js(js);
            }
        }

        void Sair()
        {
            icone.Visible = false;
            try { if (controle != null && !controle.HasExited) controle.Kill(); } catch { }   // o Carteirada, se ligado, continua
            ExitThread();
        }
    }
}
