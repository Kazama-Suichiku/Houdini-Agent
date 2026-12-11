// Reads heightmaps and masks into a float grid: 16-bit / 8-bit / 32-bit-float RAW, and PNG (own decoder: 8 and 16 bit
// grey / grey+alpha / RGB / RGBA, so 16-bit PNG keeps its precision; palette / interlaced / JPG go through Unity's loader at 8 bit).
// Row 0 of the grid is the first row stored in the file (top row of an image) for every format.
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using UnityEngine;

namespace HoudiniAgent.Unity
{
    sealed class GridImage
    {
        public int W, H;
        public float[] V;
        public string Format;
        public bool Metres;     // float RAW: values are heights in metres, not 0..1

        public float At(int x, int y) => V[y * W + x];

        /// Bilinear sample, u along the row (x), v across rows (0 = first row in the file).
        public float Sample(float u, float v)
        {
            float fx = Mathf.Clamp01(u) * (W - 1), fy = Mathf.Clamp01(v) * (H - 1);
            int x0 = (int)fx, y0 = (int)fy;
            int x1 = Math.Min(x0 + 1, W - 1), y1 = Math.Min(y0 + 1, H - 1);
            float tx = fx - x0, ty = fy - y0;
            float a = Mathf.Lerp(At(x0, y0), At(x1, y0), tx);
            float b = Mathf.Lerp(At(x0, y1), At(x1, y1), tx);
            return Mathf.Lerp(a, b, ty);
        }

        public void Flip(bool flipX, bool flipY)
        {
            if (!flipX && !flipY) return;
            var o = new float[V.Length];
            for (int y = 0; y < H; y++)
            for (int x = 0; x < W; x++)
                o[y * W + x] = V[(flipY ? H - 1 - y : y) * W + (flipX ? W - 1 - x : x)];
            V = o;
        }

        public void MinMax(out float lo, out float hi)
        {
            lo = float.MaxValue;
            hi = float.MinValue;
            foreach (float f in V)
            {
                if (f < lo) lo = f;
                if (f > hi) hi = f;
            }
        }

        /// path: absolute file or project path (Assets/...). channel: r g b a luma (images only).
        public static GridImage Load(string path, string channel = "r", string byteOrder = "little", int rawWidth = 0, int rawBits = 0)
        {
            if (string.IsNullOrEmpty(path)) throw new Exception("缺少文件路径");
            if (!File.Exists(path)) throw new Exception("文件不存在：" + path);
            string ext = Path.GetExtension(path).ToLowerInvariant();
            byte[] bytes = File.ReadAllBytes(path);
            if (ext == ".raw" || ext == ".r16" || ext == ".r8" || ext == ".r32" || ext == ".f32" || ext == ".bin")
                return LoadRaw(bytes, ext, byteOrder, rawWidth, rawBits);
            if (bytes.Length > 8 && bytes[0] == 0x89 && bytes[1] == (byte)'P' && bytes[2] == (byte)'N' && bytes[3] == (byte)'G')
            {
                var g = DecodePng(bytes, channel);
                if (g != null) return g;
            }
            return LoadWithUnity(bytes, channel, ext);
        }

        static GridImage LoadRaw(byte[] b, string ext, string byteOrder, int w, int bits)
        {
            if (bits == 0) bits = ext == ".r8" ? 8 : ext == ".r32" || ext == ".f32" ? 32 : 0;
            if (bits == 0)
            {
                // .raw / .r16: 16-bit unless the size only fits 8-bit
                int n16 = (int)Math.Round(Math.Sqrt(b.Length / 2.0));
                int n8 = (int)Math.Round(Math.Sqrt(b.Length));
                bits = w > 0 || n16 * n16 * 2 == b.Length ? 16 : n8 * n8 == b.Length ? 8 : 16;
            }
            int bpp = bits / 8;
            int count = b.Length / bpp;
            if (w <= 0) w = (int)Math.Round(Math.Sqrt(count));
            if (w <= 1 || count % w != 0)
                throw new Exception("RAW 大小 " + b.Length + " 字节不是正方形 " + bits + " 位高度图；非正方形请给 raw_width，8 位给 raw_bits=8");
            int h = count / w;
            bool big = byteOrder.StartsWith("b", StringComparison.OrdinalIgnoreCase) || byteOrder.Equals("mac", StringComparison.OrdinalIgnoreCase);
            var g = new GridImage { W = w, H = h, V = new float[w * h], Format = "raw" + bits + (bits > 8 ? (big ? " big-endian" : " little-endian") : "") };
            for (int i = 0; i < w * h; i++)
            {
                int o = i * bpp;
                if (bits == 8) g.V[i] = b[o] / 255f;
                else if (bits == 16) g.V[i] = (big ? (b[o] << 8) | b[o + 1] : b[o] | (b[o + 1] << 8)) / 65535f;
                else
                {
                    if (big) Array.Reverse(b, o, 4);
                    g.V[i] = BitConverter.ToSingle(b, o);
                }
            }
            g.Metres = bits == 32;
            return g;
        }

        static int Chan(string channel, int channels)
        {
            switch ((channel ?? "r").ToLowerInvariant())
            {
                case "g": return channels >= 3 ? 1 : 0;
                case "b": return channels >= 3 ? 2 : 0;
                case "a": return channels == 2 ? 1 : channels == 4 ? 3 : -1;
                case "luma": case "luminance": case "l": return channels >= 3 ? -2 : 0;
                default: return 0;
            }
        }

        static GridImage DecodePng(byte[] b, string channel)
        {
            int pos = 8, w = 0, h = 0, depth = 0, ct = 0, interlace = 0;
            var idat = new MemoryStream();
            while (pos + 8 <= b.Length)
            {
                int len = (b[pos] << 24) | (b[pos + 1] << 16) | (b[pos + 2] << 8) | b[pos + 3];
                string type = System.Text.Encoding.ASCII.GetString(b, pos + 4, 4);
                int data = pos + 8;
                if (type == "IHDR")
                {
                    w = (b[data] << 24) | (b[data + 1] << 16) | (b[data + 2] << 8) | b[data + 3];
                    h = (b[data + 4] << 24) | (b[data + 5] << 16) | (b[data + 6] << 8) | b[data + 7];
                    depth = b[data + 8];
                    ct = b[data + 9];
                    interlace = b[data + 12];
                }
                else if (type == "IDAT") idat.Write(b, data, len);
                else if (type == "IEND") break;
                pos = data + len + 4;
            }
            int channels = ct == 0 ? 1 : ct == 2 ? 3 : ct == 4 ? 2 : ct == 6 ? 4 : 0;
            if (channels == 0 || interlace != 0 || (depth != 8 && depth != 16) || w <= 0 || h <= 0) return null;
            byte[] raw;
            idat.Position = 2;      // zlib header
            using (var z = new DeflateStream(idat, CompressionMode.Decompress))
            using (var o = new MemoryStream())
            {
                z.CopyTo(o);
                raw = o.ToArray();
            }
            int bpp = channels * depth / 8, stride = w * bpp;
            if (raw.Length < (stride + 1) * h) throw new Exception("PNG 数据不完整");
            var cur = new byte[stride];
            var prev = new byte[stride];
            int c = Chan(channel, channels);
            var g = new GridImage { W = w, H = h, V = new float[w * h], Format = "png " + depth + "-bit " + (channels == 1 ? "grey" : channels == 2 ? "grey+alpha" : channels == 3 ? "RGB" : "RGBA") };
            float max = depth == 16 ? 65535f : 255f;
            for (int y = 0; y < h; y++)
            {
                int rp = y * (stride + 1);
                int f = raw[rp];
                Buffer.BlockCopy(raw, rp + 1, cur, 0, stride);
                for (int i = 0; i < stride; i++)
                {
                    int left = i >= bpp ? cur[i - bpp] : 0, up = prev[i], ul = i >= bpp ? prev[i - bpp] : 0;
                    int add;
                    switch (f)
                    {
                        case 1: add = left; break;
                        case 2: add = up; break;
                        case 3: add = (left + up) >> 1; break;
                        case 4:
                            int p = left + up - ul, pa = Math.Abs(p - left), pb = Math.Abs(p - up), pc = Math.Abs(p - ul);
                            add = pa <= pb && pa <= pc ? left : pb <= pc ? up : ul;
                            break;
                        default: add = 0; break;
                    }
                    cur[i] = (byte)(cur[i] + add);
                }
                for (int x = 0; x < w; x++)
                {
                    float S(int ch) => depth == 16 ? ((cur[x * bpp + ch * 2] << 8) | cur[x * bpp + ch * 2 + 1]) / max : cur[x * bpp + ch] / max;
                    g.V[y * w + x] = c == -1 ? 1f : c == -2 ? 0.2126f * S(0) + 0.7152f * S(1) + 0.0722f * S(2) : S(c);
                }
                var t = prev;
                prev = cur;
                cur = t;
            }
            return g;
        }

        static GridImage LoadWithUnity(byte[] bytes, string channel, string ext)
        {
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false, true);
            try
            {
                if (!tex.LoadImage(bytes)) throw new Exception("不支持的图片格式 " + ext + "（支持 PNG、JPG、RAW/R16/R32）");
                int w = tex.width, h = tex.height;
                var px = tex.GetPixels32();
                var g = new GridImage { W = w, H = h, V = new float[w * h], Format = ext.TrimStart('.') + " 8-bit (Unity loader)" };
                int c = Chan(channel, 4);
                for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                {
                    var p = px[(h - 1 - y) * w + x];        // Unity textures start at the bottom row
                    g.V[y * w + x] = c == -2 ? (0.2126f * p.r + 0.7152f * p.g + 0.0722f * p.b) / 255f
                        : (c == 0 ? p.r : c == 1 ? p.g : c == 2 ? p.b : p.a) / 255f;
                }
                return g;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(tex);
            }
        }
    }
}
