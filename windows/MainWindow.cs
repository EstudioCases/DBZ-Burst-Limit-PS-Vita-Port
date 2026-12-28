using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Arena228
{
    internal sealed class ActionButton : Button
    {
        internal Color BaseFill = Color.White, Border = Artwork.Edge;
        internal float Ratio = 1;
        private bool hot, pressed;
        internal ActionButton() {
            UseVisualStyleBackColor = false;
            DoubleBuffered = true;
            Cursor = Cursors.Hand;
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            ForeColor = Artwork.Ink;
        }
        protected override void OnMouseEnter(EventArgs e) { hot = true; base.OnMouseEnter(e); Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { hot = pressed = false; base.OnMouseLeave(e); Invalidate(); }
        protected override void OnMouseDown(MouseEventArgs e) { pressed = true; base.OnMouseDown(e); Invalidate(); }
        protected override void OnMouseUp(MouseEventArgs e) { pressed = false; base.OnMouseUp(e); Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            Color fill = !Enabled ? Color.FromArgb(230,235,242) : pressed ? ControlPaint.Dark(BaseFill, .05f) :
                         hot ? (BaseFill == Color.White ? Color.FromArgb(242,246,251) :
                                ControlPaint.Light(BaseFill,.30f)) : BaseFill;
            using (var shape = Artwork.Curve(new RectangleF(.6f,.6f,Width-1.2f,Height-1.2f),8*Ratio))
            using (var b = new SolidBrush(fill))
            using (var p = new Pen(Focused && ShowFocusCues ? Color.DodgerBlue : Border,
                                  Focused && ShowFocusCues ? 2f : 1f)) {
                g.FillPath(b,shape); g.DrawPath(p,shape);
            }
            TextRenderer.DrawText(g,Text,Font,ClientRectangle, Enabled ? ForeColor : Artwork.Muted,
                TextFormatFlags.VerticalCenter|TextFormatFlags.HorizontalCenter|TextFormatFlags.NoPrefix);
        }
    }

    internal sealed class MainWindow : Form
    {
        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr handle, int attr, ref int value, int size);

        [DllImport("user32.dll",CharSet=CharSet.Unicode)]
        private static extern IntPtr SendMessage(IntPtr handle, int message, IntPtr param, string text);
        private readonly TextBox source = new TextBox(), target = new TextBox();
        private readonly ActionButton browse, file, choose, launch, inspect, locale, info, openLog;
        private readonly System.Windows.Forms.Timer clock = new System.Windows.Forms.Timer();
        private readonly Stopwatch elapsed = new Stopwatch();
        private readonly float scale;
        private bool spanish;
        private string tag = "idle", detail = "", result = "", logfile = "";
        private int progress;
        private CancellationTokenSource cancellation;
        private bool closing;
        private bool Busy { get { return cancellation != null; } }
        private string T(string es, string en) { return spanish ? es : en; }
        private int P(int n) { return (int)Math.Round(n * scale); }
        private Rectangle Area(int x, int y, int w, int h) { return new Rectangle(P(x),P(y),P(w),P(h)); }
        private Font Face(float size, FontStyle style = FontStyle.Regular, string name = "Segoe UI") {
            return new Font(name, size * scale, style, GraphicsUnit.Pixel);
        }
        private ActionButton Make(int x, int y, int w, int h, string name, EventHandler click) {
            var b = new ActionButton { Name = name, Bounds = Area(x,y,w,h), Ratio = scale,
                                       Font = Face(14,FontStyle.Bold), BackColor = BackColor };
            b.Click += click; Controls.Add(b);
            return b;
        }
        private void Edit(TextBox box, string name, int y, int width) {
            box.Name = name;
            box.Bounds = Area(54,y+11,width-30,24);
            box.BorderStyle = BorderStyle.None;
            box.BackColor = Color.White;
            box.ForeColor = Artwork.Ink;
            box.Font = Face(15);
            box.AllowDrop = true;
            box.DragEnter += (s,e) => {
                if (!Busy && e.Data.GetDataPresent(DataFormats.FileDrop)) e.Effect = DragDropEffects.Copy;
            };
            box.DragDrop += (s,e) => {
                string[] files = e.Data.GetData(DataFormats.FileDrop) as string[];
                if (files != null && files.Length == 1 && !Busy) box.Text = files[0];
            };
            box.TextChanged += (s,e) => {
                if (!Busy) { tag = "idle"; result = detail = ""; progress = 0; UpdateText(); }
            };
            Controls.Add(box);
        }
        internal MainWindow(bool? initial = null) {
            spanish = initial ?? CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "es";
            using (var g = Graphics.FromHwnd(IntPtr.Zero)) {
                Rectangle work = Screen.PrimaryScreen.WorkingArea;
                scale = Math.Max(.76f, Math.Min(g.DpiX / 96f, Math.Min((work.Height-65)/592f,(work.Width-32)/824f)));
            }
#if PREVIEW
            if (initial.HasValue) scale = 2f;
#endif
            AutoScaleMode = AutoScaleMode.None;
            DoubleBuffered = true;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(P(824),P(592));
            MaximizeBox = false;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            Font = Face(14);
            Text = "Burst Limit  ·  PS Vita Builder     /     EstudioCases";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            BackColor = Color.FromArgb(247,248,251);
            Edit(source,"source",202,510);
            browse = Make(562,202,112,44,"sourceFolder",(s,e) => Folder(source));
            file = Make(684,202,100,44,"sourceFile",(s,e) => ChooseFile());
            Edit(target,"destination",320,622);
            choose = Make(674,320,110,44,"destinationFolder",(s,e) => Folder(target));
            launch = Make(533,490,251,54,"build", async (s,e) => await Launch());
            launch.BaseFill = Artwork.Accent; launch.Border = Color.FromArgb(245,150,29);
            launch.Font = Face(16,FontStyle.Bold);
            inspect = Make(40,497,195,40,"verify", async (s,e) => await Verify());
            info = Make(244,497,93,40,"help",(s,e) => HelpDialog());
            openLog = Make(346,497,122,40,"log",(s,e) => Open(logfile));
            locale = Make(762,10,50,27,"language",(s,e) => { spanish = !spanish; UpdateText(); });
            locale.BackColor = Artwork.Ink; locale.BaseFill = Color.FromArgb(38,60,88);
            locale.ForeColor = Color.White; locale.Border = Color.FromArgb(94,117,148);
            AcceptButton = launch;
            AllowDrop = true;
            DragEnter += (s,e) => {
                if (!Busy && e.Data.GetDataPresent(DataFormats.FileDrop)) e.Effect = DragDropEffects.Copy;
            };
            DragDrop += (s,e) => {
                string[] list = e.Data.GetData(DataFormats.FileDrop) as string[];
                if (!Busy && list != null && list.Length == 1) source.Text = list[0];
            };
            clock.Interval = 1000;
            clock.Tick += (s,e) => Invalidate(Area(40,404,744,78));
            FormClosing += (s,e) => {
                if (!Busy) return;
                e.Cancel = true;
                if (ConfirmCancel()) { closing = true; cancellation.Cancel(); }
            };
            UpdateText();
        }
        protected override void OnHandleCreated(EventArgs e) {
            base.OnHandleCreated(e);
            try {
                int dark = 1;
                DwmSetWindowAttribute(Handle,20,ref dark,sizeof(int));
            } catch (DllNotFoundException) {}
        }
        private void UpdateText() {
            if (launch == null) return;
            locale.Text = T("EN","ES");
            browse.Text = T("Carpeta","Folder");
            file.Text = T("Archivo","File");
            choose.Text = T("Elegir","Browse");
            source.AccessibleName = T("Copia PAL de Xbox 360","Xbox 360 PAL copy");
            SendMessage(source.Handle, 0x1501, new IntPtr(1), T("Arrastra aquí tu copia PAL","Drag your PAL copy here"));
            SendMessage(target.Handle, 0x1501, new IntPtr(1), T("Carpeta donde se creará BurstLimitVita","Folder for the new BurstLimitVita directory"));
            target.AccessibleName = T("Carpeta de destino","Output folder");
            inspect.Text = T("Verificar conversión","Verify conversion");
            info.Text = T("Guía","Guide");
            openLog.Text = T("Ver registro","View log");
            openLog.Visible = !Busy && logfile != "" && File.Exists(logfile);
            launch.Text = Busy ? T("Cancelar","Cancel") :
                result != "" ? T("Abrir carpeta","Open folder") : T("Crear VPK y datos","Build VPK and data");
            browse.Enabled = file.Enabled = choose.Enabled = inspect.Enabled = !Busy;
            source.ReadOnly = target.ReadOnly = Busy;
            launch.Enabled = !Busy || !cancellation.IsCancellationRequested;
            Invalidate(true);
        }
        private void Folder(TextBox box) {
            using (var picker = new FolderBrowserDialog()) {
                picker.ShowNewFolderButton = box == target;
                picker.Description = box == source ? T("Elige la carpeta con default.xex y LONG2DATA.",
                    "Select the folder with default.xex and LONG2DATA.") :
                    T("Elige una carpeta del PC para crear el paquete.", "Choose an output folder on the PC.");
                if (Directory.Exists(box.Text)) picker.SelectedPath = box.Text;
                if (picker.ShowDialog(this) == DialogResult.OK) box.Text = picker.SelectedPath;
            }
        }
        private void ChooseFile() {
            using (var picker = new OpenFileDialog()) {
                picker.Filter = T("Copia PAL","PAL copy") + "|*.iso;*.xiso;default.xex;LONG2DATA_EU.CPK|ISO|*.iso;*.xiso|Xbox 360|default.xex";
                if (picker.ShowDialog(this) == DialogResult.OK) source.Text = picker.FileName;
            }
        }
        private void Open(string path) {
            try {
                if (Directory.Exists(path)) Process.Start(new ProcessStartInfo("explorer.exe","\"" + path + "\"") { UseShellExecute = true });
                else if (File.Exists(path) && Path.GetExtension(path) == ".log")
                    Process.Start(new ProcessStartInfo("notepad.exe","\"" + path + "\"") { UseShellExecute = true });
            } catch (Exception ex) { MessageBox.Show(this,ex.Message,Text); }
        }
        private bool ConfirmCancel() {
            return MessageBox.Show(this,T("¿Detener la conversión? Para continuar tendrás que iniciarla de nuevo.",
               "Stop conversion? A new run will start from the beginning."),Text,
               MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2) == DialogResult.Yes;
        }
        private async Task Launch() {
            if (Busy) { if (ConfirmCancel()) { cancellation.Cancel(); UpdateText(); } return; }
            if (result != "") { Open(result); return; }
            if (String.IsNullOrWhiteSpace(source.Text)) { source.Focus(); Folder(source); return; }
            if (String.IsNullOrWhiteSpace(target.Text)) { target.Focus(); Folder(target); return; }
            await Start(new Request { Mode = "build", Source = source.Text.Trim().Trim('"'), Output = target.Text.Trim().Trim('"') });
        }
        private async Task Verify() {
            using (var picker = new OpenFileDialog()) {
                picker.Title = T("Abre SHA256SUMS.txt en la carpeta generada","Open SHA256SUMS.txt in the generated folder");
                picker.Filter = "SHA256SUMS.txt|SHA256SUMS.txt";
                if (Directory.Exists(result)) picker.InitialDirectory = result;
                if (picker.ShowDialog(this) != DialogResult.OK) return;
                string dir = Path.GetDirectoryName(picker.FileName);
                await Start(new Request { Mode = "verify", Source = dir, Output = Path.GetTempPath() });
            }
        }
        private async Task Start(Request req) {
            cancellation = new CancellationTokenSource();
            var token = cancellation.Token;
            var op = new Operation();
            op.Notify = (state, amount, value) => BeginInvoke(new Action(() => {
                tag = state; progress = amount; detail = value;
                if (tag == "complete" || tag == "verified") result = value;
                Invalidate(Area(40,403,744,80));
            }));
            tag = "unpack"; progress = 0; detail = result = logfile = "";
            elapsed.Restart(); clock.Start(); UpdateText();
            try {
                int rc = await Task.Run(() => op.Run(req, token));
                logfile = op.LogPath;
                if (rc == 0) result = op.OutputPath;
                else if (rc != 130 && !closing) {
                    tag = "error"; detail = op.ErrorCode;
                    MessageBox.Show(this,ErrorMessage() + (File.Exists(logfile) ?
                        "\n\n" + T("Registro","Log") + "\n" + logfile : ""), Text,
                        MessageBoxButtons.OK,MessageBoxIcon.Warning);
                }
            } finally {
                clock.Stop(); elapsed.Stop();
                cancellation.Dispose(); cancellation = null; UpdateText();
                if (closing) Close();
            }
        }
        private void HelpDialog() {
            string body = T(
                "1. Selecciona tu edición PAL europea de Xbox 360. Puedes usar una carpeta que contenga default.xex y LONG2DATA o una ISO XDVDFS legible.\n\n" +
                "2. Elige un destino en el PC. Necesitas 36 GiB libres en NTFS o 48 GiB en otras unidades. Se crea una carpeta nueva. Si ya existe, se añade un número.\n\n" +
                "3. El conversor comprueba el disco y descarga FFmpeg 9.1 de GyanD desde GitHub (119 MB). Para trabajar sin Internet coloca ffmpeg-9.1-essentials_build.zip junto al programa. Se comprueba su SHA-256 antes de usarlo.\n\n" +
                "4. Guarda tus partidas. Si tienes los datos de Arena 223 a 227, instala solo Arena228.vpk. Para una instalación completa reserva 14 GiB y sigue LEEME.txt.\n\n" +
                "Todos los archivos del juego se procesan en tu PC. Conserva el resultado para uso personal. Versus incluye Ad Hoc y Batalla online. Sincronizar los trofeos es opcional.",
                "1. Select your European PAL Xbox 360 copy. Use a folder containing default.xex and LONG2DATA or a readable XDVDFS ISO.\n\n" +
                "2. Select a destination on the PC with 36 GiB free on NTFS or 48 GiB on other drives. A new numbered folder is created if needed.\n\n" +
                "3. After checking your disc, the tool downloads FFmpeg 9.1 from GyanD on GitHub (119 MB). For offline use place ffmpeg-9.1-essentials_build.zip next to this application. Its SHA-256 is checked before use.\n\n" +
                "4. Back up your saves. If you have the data from Arena 223 to 227, install only Arena228.vpk. For a full install, allow 14 GiB and follow LEEME.txt.\n\n" +
                "Game files are processed on your PC. Keep the output for personal use. Versus includes Ad Hoc and Online battle. Trophy sync is optional.");
            MessageBox.Show(this,body,T("Cómo preparar el juego","Preparing the game"),MessageBoxButtons.OK,MessageBoxIcon.Information);
        }
        private string ErrorMessage() {
            string[] bits = detail.Split(new[]{','}, 2);
            string item = bits.Length == 2 ? bits[1] : "";
            switch (bits[0]) {
                case "missing": return T("Falta el archivo ","Missing file ") + item;
                case "short": case "edition": return T("El archivo no coincide con la edición PAL compatible.\n",
                    "File does not match the supported PAL edition.\n") + item;
                case "folder": return T("Selecciona la carpeta que contiene default.xex y LONG2DATA o una ISO.",
                    "Select the folder containing default.xex and LONG2DATA or an ISO.");
                case "image": return T("No se reconoce una partición XDVDFS legible. Comprueba tu copia PAL.",
                    "No readable XDVDFS partition found. Check your PAL copy.");
                case "space": return T("Elige una unidad con al menos ","Choose a drive with at least ") + item + T(" GiB libres."," GiB free.");
                case "long": return T("Elige una ruta más corta, por ejemplo D:\\Vita.",
                    "Select a shorter destination path such as D:\\Vita.");
                case "separate": return T("Elige una carpeta de destino fuera de la carpeta del juego.",
                    "Choose an output folder outside your game folder.");
                case "font": return T("Falta una fuente de Windows. Comprueba Impact y Arial Negrita.\n",
                    "Windows font missing. Check Impact and Arial Bold.\n") + item;
                case "video": return T("No se pudo obtener o verificar FFmpeg. Comprueba la conexión o coloca el ZIP indicado en la guía junto al programa.",
                    "Could not obtain or verify FFmpeg. Check the connection or place the ZIP named in the guide next to the app.");
                case "io": return T("Error al leer o escribir. Revisa el espacio y los permisos.\n",
                    "Read or write error. Check space and permissions.\n") + item;
                default: return T("No se ha podido completar el proceso.\n","Could not complete the operation.\n") + item;
            }
        }
        private string StageName(string name) {
            switch(name) {
                case "models": return T("Personajes","Characters");
                case "motion": return T("Animaciones","Animations");
                case "menus": return T("Menús","Menus");
                case "story": return T("Historia","Story");
                case "audio": return T("Sonido","Audio");
                case "movies": return T("Vídeos","Movies");
                default: return "";
            }
        }
        private string Status() {
            switch(tag) {
                case "unpack": return T("Preparando herramientas…","Preparing tools…");
                case "input": return T("Comprobando edición PAL…","Checking PAL edition…");
                case "video": return T("Preparando FFmpeg 9.1…","Preparing FFmpeg 9.1…");
                case "convert": return string.Join("  ·  ",detail.Split(',').Select(StageName));
                case "pack": return T("Generando y comprobando el paquete…","Building and checking the package…");
                case "complete": return T("Conversión terminada. Abre LEEME.txt para instalar.","Conversion complete. Open LEEME.txt to install.");
                case "verified": return T("VPK y datos verificados.","VPK and data verified.");
                case "verify": return T("Verificando archivos de la conversión…","Verifying converted files…");
                case "error": return T("No se ha podido completar. Consulta el registro.","Could not finish. Check the log.");
                case "cancelled": return T("Conversión cancelada.","Conversion cancelled.");
                default:
                    return String.IsNullOrWhiteSpace(source.Text) || String.IsNullOrWhiteSpace(target.Text) ?
                    T("Selecciona el juego y el destino para empezar.","Choose the game and output folder to start.") :
                    T("Listo para comprobar la edición PAL.","Ready to check the PAL edition.");
            }
        }
        private void Write(Graphics g, string value, int x, int y, int width, int height,
                           float size, Color color, bool bold = false, bool right = false,
                           string family = "Segoe UI") {
            using (var f = Face(size,bold ? FontStyle.Bold : FontStyle.Regular,family))
                TextRenderer.DrawText(g,value,f,Area(x,y,width,height),color,
                    TextFormatFlags.NoPadding | TextFormatFlags.SingleLine | TextFormatFlags.NoPrefix |
                    TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis |
                    (right ? TextFormatFlags.Right : TextFormatFlags.Left));
        }
        private void Field(Graphics g, int y, int width) {
            using (var shape = Artwork.Curve(Area(40,y,width,44),8 * scale))
            using (var pen = new Pen(Artwork.Edge,1)) {
                g.FillPath(Brushes.White,shape);
                g.DrawPath(pen,shape);
            }
        }
#if PREVIEW
        internal void SavePreview(string path) {
            using (var shot = new Bitmap(ClientSize.Width, ClientSize.Height, System.Drawing.Imaging.PixelFormat.Format24bppRgb)) {
                using (var g = Graphics.FromImage(shot)) {
                    g.Clear(BackColor);
                    OnPaint(new PaintEventArgs(g, ClientRectangle));
                }
                foreach (Control child in Controls) {
                    if (child == openLog) continue;
                    child.CreateControl();
                    child.DrawToBitmap(shot, child.Bounds);
                }
                shot.Save(path, System.Drawing.Imaging.ImageFormat.Png);
            }
        }
#endif
        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            var g = e.Graphics;
            GraphicsState state = g.Save();
            g.ScaleTransform(scale,scale);
            Artwork.Banner(g,824,144);
            g.Restore(state);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            Write(g,"DRAGON BALL Z",34,17,332,24,15,Artwork.Golden,true);
            Write(g,"BURST LIMIT",31,32,356,68,49,Color.White,true,false,"Segoe UI Black");
            Write(g,T("Conversor PAL de Xbox 360 para PS Vita","Xbox 360 PAL converter for PS Vita"),
                  35,96,337,26,16,Color.FromArgb(202,218,237));
            Write(g,"01",40,164,34,27,15,Color.FromArgb(178,88,0),true);
            Write(g,T("Copia del juego","Game source"),72,163,384,29,18,Artwork.Ink,true);
            Write(g,T("Admite carpeta, ISO o default.xex","Folder, ISO or default.xex"),411,165,373,26,14,Artwork.Muted,false,true);
            Field(g,202,510);
            Write(g,"02",40,282,34,27,15,Color.FromArgb(178,88,0),true);
            Write(g,T("Destino en el PC","Output on PC"),72,281,381,29,18,Artwork.Ink,true);
            Write(g,T("36 GiB libres en NTFS · 48 GiB en exFAT","36 GiB free on NTFS · 48 GiB on exFAT"),
                  390,283,394,26,14,Artwork.Muted,false,true);
            Field(g,320,622);
            string message = Status();
            if (Busy && cancellation.IsCancellationRequested) message = T("Cancelando…","Cancelling…");
            if (message == "") message = T("Finalizando…","Finishing…");
            Write(g,message,40,405,586,28,16,tag=="error" ? Color.Firebrick : Artwork.Ink,true);
            string meter = (Busy || progress > 0) ? elapsed.Elapsed.ToString(@"hh\:mm\:ss") + "    " + (progress/10) + "%" : "0%";
            Write(g,meter,618,405,166,28,15,Artwork.Muted,true,true);
            using (var track = Artwork.Curve(Area(40,443,744,9),P(4)))
            using (var bg = new SolidBrush(Color.FromArgb(222,228,237)))
            using (var fg = new SolidBrush(progress == 1000 ? Color.FromArgb(26,144,99) : Artwork.Accent)) {
                g.FillPath(bg,track);
                var state2 = g.Save();
                g.SetClip(track,CombineMode.Intersect);
                g.FillRectangle(fg,Area(40,443,744*progress/1000,9));
                g.Restore(state2);
            }
            using (var pen = new Pen(Artwork.Edge))
                g.DrawLine(pen,P(40),P(474),P(784),P(474));
            Write(g,T("FFmpeg 9.1 se descarga de GitHub (119 MB) si no aportas el ZIP.",
                      "FFmpeg 9.1 downloads from GitHub (119 MB) unless you supply the ZIP."),
                      40,552,526,26,13,Artwork.Muted);
            Write(g,"EstudioCases  /  Arena 228",562,552,222,26,13,Artwork.Muted,true,true);
        }
    }
}
