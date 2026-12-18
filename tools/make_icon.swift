// Renders the Oatmeal icon: a black-brown ring on Oatmeal orchid.
// usage: swift tools/make_icon.swift <out.png> <size> [mac]
// "mac" draws the macOS rounded-square plate with margins and a soft shadow; otherwise full-bleed square.
import AppKit

let args = CommandLine.arguments
let out = URL(fileURLWithPath: args[1])
let size = CGFloat(Int(args[2]) ?? 1024)
let mac = args.count > 3 && args[3] == "mac"

let bg = NSColor(srgbRed: 0xE2 / 255.0, green: 0x4F / 255.0, blue: 0xD4 / 255.0, alpha: 1)   // Oatmeal orchid
let ink = NSColor(srgbRed: 0x24 / 255.0, green: 0x1C / 255.0, blue: 0x17 / 255.0, alpha: 1)   // black-brown

let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size), pixelsHigh: Int(size), bitsPerSample: 8,
                           samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                           bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
let ctx = NSGraphicsContext.current!.cgContext

var plate = CGRect(x: 0, y: 0, width: size, height: size)
if mac {
    // Big Sur grid: 824/1024 plate, 185.4 corner radius, shadow below.
    let inset = size * (100.0 / 1024.0)
    plate = CGRect(x: inset, y: inset, width: size - 2 * inset, height: size - 2 * inset)
    let path = CGPath(roundedRect: plate, cornerWidth: size * 0.181, cornerHeight: size * 0.181, transform: nil)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -size * 0.01), blur: size * 0.03,
                  color: NSColor.black.withAlphaComponent(0.3).cgColor)
    ctx.addPath(path); ctx.setFillColor(bg.cgColor); ctx.fillPath()
    ctx.restoreGState()
    ctx.addPath(path); ctx.clip()
} else {
    ctx.setFillColor(bg.cgColor); ctx.fill(plate)
}

// Murmur, as the app draws it (DotField.swift › drawMurmur at rest), with far fewer, bigger particles:
// same seeds, radius sqrt-distributed over a disc, size 1.4 + 1.6·(1 − r), slightly flattened.
let centre = CGPoint(x: plate.midX, y: plate.midY)
// a medium-thick ring
let outer = plate.width * 0.30, thickness = plate.width * 0.085
let ring = CGMutablePath()
ring.addEllipse(in: CGRect(x: centre.x - outer, y: centre.y - outer, width: 2 * outer, height: 2 * outer))
let inner = outer - thickness
ring.addEllipse(in: CGRect(x: centre.x - inner, y: centre.y - inner, width: 2 * inner, height: 2 * inner))
ctx.addPath(ring)
ctx.setFillColor(ink.cgColor)
ctx.fillPath(using: .evenOdd)
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: out)
