// OCR helper for build_tests.py - uses the macOS Vision framework (no installs needed).
// Usage: ocr_vision image1.png image2.png ...   -> prints one JSON object per image:
//   {"path": "...", "lines": [{"t": text, "conf": 0-1, "x": 0-1, "y": 0-1 (from top), "w": 0-1, "h": 0-1}, ...]}
import Foundation
import Vision
import AppKit

func ocr(_ path: String) -> [String: Any] {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        return ["path": path, "lines": [], "error": "could not load image"]
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["en-US"]
    req.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    var lines: [[String: Any]] = []
    for o in (req.results ?? []) {
        guard let top = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        // positions of tokens that start with a digit-like character: used to tell the rupee sign from a "7"
        var toks: [[String: Any]] = []
        let str = top.string
        var idx = str.startIndex
        while idx < str.endIndex {
            while idx < str.endIndex && str[idx] == " " { idx = str.index(after: idx) }
            if idx >= str.endIndex { break }
            var end = idx
            while end < str.endIndex && str[end] != " " { end = str.index(after: end) }
            // skip leading brackets/quotes so "(71,94,812" is looked at from the "7"
            var start = idx
            while start < end, "([\"“".contains(str[start]) { start = str.index(after: start) }
            let tok = String(str[start..<end])
            let chars = Array(tok)
            if chars.count >= 2, "7·`'\u{2019}\u{2018}Zz".contains(chars[0]), chars[1].isNumber,
               let r = try? top.boundingBox(for: start..<end) {
                let tb = r.boundingBox
                toks.append(["s": tok, "x": tb.origin.x, "y": 1.0 - tb.origin.y - tb.size.height, "w": tb.size.width, "h": tb.size.height])
            }
            idx = end
        }
        lines.append(["t": top.string, "conf": top.confidence, "toks": toks,
                      "x": b.origin.x, "y": 1.0 - b.origin.y - b.size.height, "w": b.size.width, "h": b.size.height])
    }
    return ["path": path, "lines": lines]
}

for p in CommandLine.arguments.dropFirst() {
    let r = ocr(p)
    if let d = try? JSONSerialization.data(withJSONObject: r), let s = String(data: d, encoding: .utf8) {
        print(s)
    }
}
