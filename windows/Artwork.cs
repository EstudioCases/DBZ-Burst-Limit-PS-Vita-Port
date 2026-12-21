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
        internal static void Mark(Graphics g, float x, float y, float side) {
            GraphicsState state = g.Save();
            g.TranslateTransform(x,y); g.ScaleTransform(side / 64f,side / 64f);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (var p = Curve(new RectangleF(0,0,64,64), 14))
            using (var bg = new SolidBrush(Ink)) g.FillPath(bg,p);
            using (var orange = new SolidBrush(Accent)) {
                g.FillPolygon(orange,new Point[]{new Point(9,43), new Point(32,10), new Point(51,10),
                    new Point(32,32), new Point(44,32), new Point(19,56), new Point(27,39)});
                g.FillPolygon(Brushes.White,new Point[]{new Point(47,25),new Point(58,25),
                    new Point(40,47),new Point(38,47)});
            }
            g.Restore(state);
        }
        internal static void Banner(Graphics g, float width, float height) {
            using (var bg = new LinearGradientBrush(new RectangleF(0,0,width,height),
                       Ink, Color.FromArgb(30,53,82),0f)) g.FillRectangle(bg,0,0,width,height);
            GraphicsState state = g.Save();
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TranslateTransform(width - 245, 0);
            using (var faint = new SolidBrush(Color.FromArgb(20,130,180,228)))
            using (var edge = new Pen(Color.FromArgb(36,183,211,243),1))
            using (var orange = new SolidBrush(Accent)) {
                for (int i = 0; i < 6; ++i) {
                    int x = -115 + 52 * i;
                    g.FillPolygon(faint, new Point[]{new Point(x,144),new Point(x+88,0),
                        new Point(x+128,0),new Point(x+40,144)});
                }
                for (int i=0;i<6;i++) g.DrawLine(edge,-140+i*18,145,-53+i*18,0);
                g.FillPolygon(orange,new Point[]{new Point(-103,144), new Point(-15,0),new Point(-10,0),
                    new Point(-98,144)});
                g.FillPolygon(orange,new Point[]{new Point(-92,144), new Point(-4,0),new Point(-2,0),
                    new Point(-90,144)});
            }
            // Small schematic of the target handheld with its own lightning symbol.
            g.TranslateTransform(45,76);
            g.RotateTransform(-10);
            using (var shell = Curve(new RectangleF(-88,-40,176,80),36))
            using (var panel = Curve(new RectangleF(-50,-32,100,64),5))
            using (var stroke = new Pen(Color.FromArgb(162,185,212),2f))
            using (var light = new SolidBrush(Color.FromArgb(206,220,236)))
            using (var bg = new SolidBrush(Color.FromArgb(13,25,42)))
            using (var screen = new SolidBrush(Color.FromArgb(38,62,90)))
            using (var orange = new SolidBrush(Accent)) {
                g.FillPath(bg,shell); g.DrawPath(stroke,shell);
                g.FillPath(screen,panel);
                g.FillPolygon(orange, new Point[]{new Point(-22,6),new Point(-3,-23),new Point(16,-23),
                    new Point(1,-5),new Point(18,-5),new Point(-11,25),new Point(-4,6)});
                g.FillRectangle(light,-73,-16,18,6); g.FillRectangle(light,-67,-22,6,18);
                for (int i=0;i<4;i++) {
                    double a = Math.PI * i / 2;
                    g.FillEllipse(i==0?orange:light, (float)(64+10*Math.Cos(a))-2.8f,
                                  (float)(-13+10*Math.Sin(a))-2.8f,5.6f,5.6f);
                }
                for(int sign=-1;sign<=1;sign+=2) {
                    g.DrawEllipse(stroke,sign*63-6,9,12,12);
                    g.FillEllipse(screen,sign*63-4,11,8,8);
                }
            }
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
