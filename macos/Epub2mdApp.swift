import AppKit
import UniformTypeIdentifiers

final class DropView: NSView {
    var onFilesDropped: (([URL]) -> Void)?
    private var isHovering = false {
        didSet { needsDisplay = true }
    }

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        registerForDraggedTypes([.fileURL])
        wantsLayer = true
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        registerForDraggedTypes([.fileURL])
        wantsLayer = true
    }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)

        let rect = bounds.insetBy(dx: 22, dy: 22)
        let path = NSBezierPath(roundedRect: rect, xRadius: 18, yRadius: 18)
        let fillColor = isHovering
            ? NSColor.systemBlue.withAlphaComponent(0.14)
            : NSColor.controlBackgroundColor
        fillColor.setFill()
        path.fill()

        let border = NSBezierPath(roundedRect: rect, xRadius: 18, yRadius: 18)
        border.lineWidth = 2
        let dash: [CGFloat] = [9, 6]
        border.setLineDash(dash, count: dash.count, phase: 0)
        (isHovering ? NSColor.systemBlue : NSColor.separatorColor).setStroke()
        border.stroke()
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        guard containsEpub(sender) else { return [] }
        isHovering = true
        return .copy
    }

    override func draggingExited(_ sender: NSDraggingInfo?) {
        isHovering = false
    }

    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        isHovering = false
        let urls = fileURLs(sender).filter { $0.pathExtension.lowercased() == "epub" }
        guard !urls.isEmpty else { return false }
        onFilesDropped?(urls)
        return true
    }

    private func containsEpub(_ sender: NSDraggingInfo) -> Bool {
        fileURLs(sender).contains { $0.pathExtension.lowercased() == "epub" }
    }

    private func fileURLs(_ sender: NSDraggingInfo) -> [URL] {
        guard let items = sender.draggingPasteboard.readObjects(forClasses: [NSURL.self]) as? [URL] else {
            return []
        }
        return items
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var window: NSWindow!
    private let statusLabel = NSTextField(labelWithString: "Drop one or more EPUB files to convert")
    private let detailLabel = NSTextField(labelWithString: "Markdown output is saved to ~/Documents/Book Markdown")
    private let chooseButton = NSButton(title: "Choose EPUB Files", target: nil, action: nil)
    private let spinner = NSProgressIndicator()
    private var isConverting = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildWindow()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }

    func application(_ sender: NSApplication, openFiles filenames: [String]) {
        let urls = filenames.map(URL.init(fileURLWithPath:)).filter { $0.pathExtension.lowercased() == "epub" }
        if urls.isEmpty {
            showError("No EPUB files were provided.")
            sender.reply(toOpenOrPrint: .failure)
            return
        }
        convert(urls)
        sender.reply(toOpenOrPrint: .success)
    }

    private func buildWindow() {
        let contentRect = NSRect(x: 0, y: 0, width: 620, height: 430)
        window = NSWindow(
            contentRect: contentRect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "Epub2md"
        window.center()
        window.minSize = NSSize(width: 520, height: 360)

        let root = DropView(frame: contentRect)
        root.autoresizingMask = [.width, .height]
        root.onFilesDropped = { [weak self] urls in self?.convert(urls) }
        window.contentView = root

        let title = NSTextField(labelWithString: "Epub2md")
        title.font = .systemFont(ofSize: 30, weight: .semibold)
        title.alignment = .center
        title.translatesAutoresizingMaskIntoConstraints = false

        statusLabel.font = .systemFont(ofSize: 18, weight: .medium)
        statusLabel.alignment = .center
        statusLabel.translatesAutoresizingMaskIntoConstraints = false

        detailLabel.font = .systemFont(ofSize: 13)
        detailLabel.textColor = .secondaryLabelColor
        detailLabel.alignment = .center
        detailLabel.translatesAutoresizingMaskIntoConstraints = false

        chooseButton.target = self
        chooseButton.action = #selector(chooseFiles)
        chooseButton.bezelStyle = .rounded
        chooseButton.translatesAutoresizingMaskIntoConstraints = false

        spinner.style = .spinning
        spinner.controlSize = .regular
        spinner.isDisplayedWhenStopped = false
        spinner.translatesAutoresizingMaskIntoConstraints = false

        [title, statusLabel, detailLabel, chooseButton, spinner].forEach(root.addSubview)

        NSLayoutConstraint.activate([
            title.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            title.topAnchor.constraint(equalTo: root.topAnchor, constant: 86),

            statusLabel.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            statusLabel.topAnchor.constraint(equalTo: title.bottomAnchor, constant: 40),
            statusLabel.leadingAnchor.constraint(greaterThanOrEqualTo: root.leadingAnchor, constant: 56),
            statusLabel.trailingAnchor.constraint(lessThanOrEqualTo: root.trailingAnchor, constant: -56),

            detailLabel.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            detailLabel.topAnchor.constraint(equalTo: statusLabel.bottomAnchor, constant: 8),
            detailLabel.leadingAnchor.constraint(greaterThanOrEqualTo: root.leadingAnchor, constant: 56),
            detailLabel.trailingAnchor.constraint(lessThanOrEqualTo: root.trailingAnchor, constant: -56),

            chooseButton.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            chooseButton.topAnchor.constraint(equalTo: detailLabel.bottomAnchor, constant: 32),

            spinner.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            spinner.topAnchor.constraint(equalTo: chooseButton.bottomAnchor, constant: 22)
        ])

        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func chooseFiles() {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.allowedContentTypes = [UTType(filenameExtension: "epub") ?? .data]
        panel.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK else { return }
            self?.convert(panel.urls)
        }
    }

    private func convert(_ urls: [URL]) {
        guard !isConverting else { return }
        let epubs = urls.filter { $0.pathExtension.lowercased() == "epub" }
        guard !epubs.isEmpty else {
            showError("Please choose EPUB files.")
            return
        }

        isConverting = true
        chooseButton.isEnabled = false
        spinner.startAnimation(nil)
        statusLabel.stringValue = epubs.count == 1 ? "Converting EPUB..." : "Converting \(epubs.count) EPUB files..."
        detailLabel.stringValue = "This can take a moment for large books."

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = self?.runConverter(epubs) ?? .failure("The app was closed before conversion finished.")
            DispatchQueue.main.async {
                self?.finish(result)
            }
        }
    }

    private enum ConversionResult {
        case success([String])
        case failure(String)
    }

    private func runConverter(_ urls: [URL]) -> ConversionResult {
        guard let resourcePath = Bundle.main.resourcePath else {
            return .failure("Could not locate app resources.")
        }

        let toolURL = URL(fileURLWithPath: resourcePath).appendingPathComponent("epub2md")
        guard FileManager.default.isExecutableFile(atPath: toolURL.path) else {
            return .failure("Could not find the bundled epub2md converter.")
        }

        let outputRoot = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Documents")
            .appendingPathComponent("Book Markdown")
            .path

        let process = Process()
        process.executableURL = toolURL
        process.arguments = urls.map(\.path)
        process.environment = [
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "EPUB_MD_NOTIFY": "0",
            "EPUB_MD_OUTPUT_ROOT": outputRoot
        ]

        let stdout = Pipe()
        let stderr = Pipe()
        process.standardOutput = stdout
        process.standardError = stderr

        do {
            try process.run()
            process.waitUntilExit()
        } catch {
            return .failure(error.localizedDescription)
        }

        let stdoutText = String(data: stdout.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        let stderrText = String(data: stderr.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""

        guard process.terminationStatus == 0 else {
            let message = stderrText.trimmingCharacters(in: .whitespacesAndNewlines)
            return .failure(message.isEmpty ? "Conversion failed." : message)
        }

        let outputs = stdoutText
            .split(whereSeparator: \.isNewline)
            .map(String.init)
            .filter { line in
                var isDirectory: ObjCBool = false
                return FileManager.default.fileExists(atPath: line, isDirectory: &isDirectory) && isDirectory.boolValue
            }

        return outputs.isEmpty ? .failure("Conversion finished, but no output directory was reported.") : .success(outputs)
    }

    private func finish(_ result: ConversionResult) {
        spinner.stopAnimation(nil)
        chooseButton.isEnabled = true
        isConverting = false

        switch result {
        case .success(let outputs):
            statusLabel.stringValue = outputs.count == 1 ? "Done" : "Done: \(outputs.count) books converted"
            detailLabel.stringValue = outputs.first ?? "~/Documents/Book Markdown"
            if let first = outputs.first {
                NSWorkspace.shared.open(URL(fileURLWithPath: first))
            }
        case .failure(let message):
            statusLabel.stringValue = "Conversion failed"
            detailLabel.stringValue = message
            showError(message)
        }
    }

    private func showError(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Epub2md"
        alert.informativeText = message
        alert.alertStyle = .warning
        alert.addButton(withTitle: "OK")
        if let window {
            alert.beginSheetModal(for: window)
        } else {
            alert.runModal()
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
