using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;

namespace Arena224
{
    internal static class Artwork
    {
        internal static readonly Color Ink = Color.FromArgb(17, 29, 49);
        internal static readonly Color Muted = Color.FromArgb(81, 98, 120);
        internal static readonly Color Accent = Color.FromArgb(255, 164, 46);
        internal static readonly Color Golden = Color.FromArgb(255, 192, 69);
        internal static readonly Color Edge = Color.FromArgb(206, 214, 225);

        internal static GraphicsPath Curve(RectangleF r, float rad) {
            var p = new GraphicsPath();
            float d = rad * 2;
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Top, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.Left, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }
        // Real PNG captures from the port, compiled into the Windows application.
        private static Bitmap LoadCapture(string name) {
            var assembly = typeof(Artwork).Assembly;
            using (var stream = assembly.GetManifestResourceStream("Arena." + name + ".png")) {
                if (stream == null) throw new InvalidDataException(name);
                using (var png = new Bitmap(stream)) return new Bitmap(png);
            }
        }
        private static readonly Bitmap Title = LoadCapture("Title");
        private static readonly Bitmap Story = LoadCapture("Story");

        internal static void Mark(Graphics g, float x, float y, float side) {
            GraphicsState state = g.Save();
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            using (var edge = Curve(new RectangleF(x+side*.04f,y+side*.04f,side*.92f,side*.92f),side*.21f))
            using (var rim = new Pen(Golden,side*.065f)) {
                g.SetClip(edge);
                g.DrawImage(Title,new RectangleF(x,y,side,side),new RectangleF(367,288,153,153),GraphicsUnit.Pixel);
                g.ResetClip();
                g.DrawPath(rim,edge);
            }
            g.Restore(state);
        }
        private static void Panel(Graphics g, Bitmap image, float left, float right,
                                  float cx, float cy, float span) {
            const float slant = 43, h = 144;
            float w = right-left+slant;
            var state = g.Save();
            var quad = new PointF[] {new PointF(left+slant,0),new PointF(right+slant,0),
                                     new PointF(right,h),new PointF(left,h)};
            using (var path = new GraphicsPath()) {
                path.AddPolygon(quad);
                g.SetClip(path,CombineMode.Intersect);
                float sh = span * h / w;
                g.DrawImage(image, new RectangleF(left,0,w,h),new RectangleF(cx-span/2,cy-sh/2,span,sh),
                            GraphicsUnit.Pixel);
            }
            g.Restore(state);
            using (var border = new Pen(Ink,5)) g.DrawLine(border,left+slant,-1,left,h+1);
            using (var edge = new Pen(Golden,1.7f)) g.DrawLine(edge,left+slant+1,-1,left+1,h+1);
        }

        internal static void Banner(Graphics g, float width, float height) {
            GraphicsState state = g.Save();
            g.SetClip(new RectangleF(0,0,width,height),CombineMode.Intersect);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            using (var bg = new SolidBrush(Ink)) g.FillRectangle(bg,0,0,width,height);
            Panel(g,Story,375,517,448,227,394);
            Panel(g,Title,517,661,444,361,202);
            Panel(g,Title,661,843,752,213,206);
            using (var edge = new SolidBrush(Accent)) g.FillRectangle(edge,0,height-3,width,3);
            g.Restore(state);
        }
#if ICON_BUILD
        public static void Main(string[] args) {
            var sizes = new int[] {16,24,32,48,64,96,128,256};
            var images = new List<byte[]>();
            foreach (int side in sizes) {
                using (var bmp = new Bitmap(side, side))
                using (var g = Graphics.FromImage(bmp))
                using (var stream = new MemoryStream()) {
                    g.Clear(Color.Transparent); Mark(g, 0, 0, side);
                    bmp.Save(stream,ImageFormat.Png);
                    images.Add(stream.ToArray());
                }
            }
            using (var file = new BinaryWriter(File.Create(args[0]))) {
                file.Write((ushort)0); file.Write((ushort)1); file.Write((ushort)images.Count);
                int offset = 6+16*images.Count;
                for (int i=0;i<images.Count;i++) {
                    file.Write((byte)sizes[i]); file.Write((byte)sizes[i]);
                    file.Write((ushort)0); file.Write((ushort)1); file.Write((ushort)32);
                    file.Write(images[i].Length); file.Write(offset); offset+=images[i].Length;
                }
                foreach (var img in images) file.Write(img);
            }
        }
#endif
    }
}
