// Reads the text of one page image with macOS's own text recognition (Vision), on this Mac; nothing is sent.
// swift v6_read_image.swift <png>   prints one recognised line per row, top to bottom, with its box.
import Foundation
import Vision
import AppKit

let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let img = NSImage(contentsOf: url), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("cannot read image\n".data(using: .utf8)!); exit(1)
}
let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection = false        // no guessing at words: what is printed, or nothing
try VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
var rows: [[String: Any]] = []
for o in req.results ?? [] {
    guard let c = o.topCandidates(1).first else { continue }
    let b = o.boundingBox
    rows.append(["text": c.string, "conf": c.confidence, "x0": b.minX, "x1": b.maxX, "top": 1 - b.maxY, "bottom": 1 - b.minY])
}
let data = try JSONSerialization.data(withJSONObject: rows, options: [])
print(String(data: data, encoding: .utf8)!)
