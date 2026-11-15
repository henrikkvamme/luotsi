// Fingertip: the controls shown over the glasses' camera preview.

import SwiftUI

struct FingertipPanel: View {
  @Bindable var controller = FingertipController.shared
  @State private var request = ""
  @State private var showSettings = false
  @State private var datasetTick = 0
  @FocusState private var typing: Bool

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(controller.status)
        .font(.title3.weight(.semibold))
        .foregroundStyle(.white)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityAddTraits(.updatesFrequently)

      Text(GlassesHUD.shared.note)
        .font(.caption.monospaced())
        .foregroundStyle(.yellow)
      if !controller.debug.isEmpty {
        Text(controller.debug)
          .font(.caption.monospaced())
          .foregroundStyle(.yellow)
      }

      Button {
        typing = false
        controller.listen()
      } label: {
        Label(
          controller.phase == .listening
            ? (controller.heard.isEmpty ? "Listening…" : controller.heard) : "Speak",
          systemImage: "mic.fill"
        )
        .font(.title2.weight(.bold))
        .frame(maxWidth: .infinity, minHeight: 64)
      }
      .buttonStyle(.borderedProminent)
      .tint(controller.phase == .listening ? .red : .blue)
      .accessibilityHint("Ask for a door, the exit, or a button to press")

      HStack {
        TextField("Where is the door?", text: $request)
          .textFieldStyle(.roundedBorder)
          .focused($typing)
          .submitLabel(.send)
          .onSubmit(send)
        Button("Ask", action: send)
          .buttonStyle(.borderedProminent)
          .disabled(request.trimmingCharacters(in: .whitespaces).isEmpty)
      }

      HStack {
        ForEach(["Where is the exit?", "Pick up the can", "What is in front of me?"], id: \.self) { preset in
          Button(preset) {
            typing = false
            controller.ask(preset)
          }
          .font(.footnote)
          .buttonStyle(.bordered)
          .tint(.white)
        }
      }

      HStack {
        Toggle("Keep looking as I move", isOn: $controller.alwaysOn)
          .foregroundStyle(.white)
        if controller.phase != .idle {
          Button("Stop") { controller.stop() }
            .buttonStyle(.bordered)
            .tint(.red)
        }
      }

      Toggle("Listen for \"Hey Luotsi\"", isOn: $controller.wakeWord)
        .foregroundStyle(.white)
      Button {
        controller.stageMode = true
      } label: {
        Label("Stage view (live demo)", systemImage: "rectangle.on.rectangle")
          .frame(maxWidth: .infinity)
      }
      .buttonStyle(.borderedProminent)
      .tint(.purple)

      RoutePanel()

      Button {
        DatasetRecorder.shared.toggle(session: controller.session)
        datasetTick += 1
      } label: {
        Label(
          DatasetRecorder.shared.isActive ? "Stop dataset recording" : "Record dataset (video + IMU)",
          systemImage: DatasetRecorder.shared.isActive ? "stop.circle.fill" : "record.circle")
      }
      .buttonStyle(.bordered)
      .tint(DatasetRecorder.shared.isActive ? .red : .white)
      TimelineView(.periodic(from: .now, by: 1)) { _ in
        let line = DatasetRecorder.shared.summary
        if !line.isEmpty || datasetTick >= 0 {
          Text(line).font(.caption.monospaced()).foregroundStyle(.yellow)
        }
      }

      if !DemoRecorder.shared.message.isEmpty {
        Text(DemoRecorder.shared.message).font(.caption).foregroundStyle(.yellow)
      }

      DisclosureGroup("Settings", isExpanded: $showSettings) {
        Toggle("High resolution (720×1280)", isOn: $controller.mappingResolution)
        Text("Sharper picture for mapping walks and demo videos. Takes effect when the preview is restarted. The frame rate may drop over Bluetooth.")
          .font(.caption)
          .foregroundStyle(.white.opacity(0.8))
        Picker("Ping volume", selection: $controller.volume) {
          ForEach(FingertipController.Volume.allCases) { Text($0.rawValue.capitalized).tag($0) }
        }
        .pickerStyle(.segmented)
        Button("Test ping: left, then right") { controller.testPing() }
          .buttonStyle(.bordered)
          .tint(.white)
        TextField("Server address", text: $controller.serverAddress)
          .textFieldStyle(.roundedBorder)
          .keyboardType(.URL)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
        Text("Points at doors and buttons. Does not detect obstacles, steps or traffic. One still image per look goes to Claude and is not stored.")
          .font(.caption)
          .foregroundStyle(.white.opacity(0.8))
      }
      .foregroundStyle(.white)
    }
    .padding(14)
    .background(.black.opacity(0.7), in: RoundedRectangle(cornerRadius: 16))
    .padding(.horizontal, 12)
  }

  private func send() {
    typing = false
    controller.ask(request)
  }
}

/// Marks the tracked target on the full-bleed preview. Approximate: the preview
/// is cropped to fill the screen, so the marker is placed for a fill crop.
struct FingertipTargetMarker: View {
  var controller = FingertipController.shared
  var frameAspect: CGFloat

  var body: some View {
    GeometryReader { geometry in
      if let box = controller.targetBox {
        let size = geometry.size
        let scale = max(size.width / frameAspect, size.height)
        let shown = CGSize(width: scale * frameAspect, height: scale)
        let origin = CGPoint(x: (size.width - shown.width) / 2, y: (size.height - shown.height) / 2)
        Rectangle()
          .stroke(.green, lineWidth: 4)
          .frame(width: box.w * shown.width, height: box.h * shown.height)
          .position(
            x: origin.x + (box.x + box.w / 2) * shown.width,
            y: origin.y + (box.y + box.h / 2) * shown.height)
      }
    }
    .allowsHitTesting(false)
  }
}

/// Teach a route once, then ask "guide me to the <name>".
struct RoutePanel: View {
  @Bindable var guide = RouteGuide.shared
  var controller = FingertipController.shared

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Route").font(.headline).foregroundStyle(.white)
        TextField("fridge", text: $guide.routeName)
          .textFieldStyle(.roundedBorder)
          .textInputAutocapitalization(.never)
          .autocorrectionDisabled()
          .disabled(guide.mode != .idle)
      }
      switch guide.mode {
      case .teaching:
        HStack {
          Button("Left turn here") { guide.markTurn("left") }
            .buttonStyle(.borderedProminent)
          Button("Right turn here") { guide.markTurn("right") }
            .buttonStyle(.borderedProminent)
        }
        HStack {
          Button("Door / step here") { guide.markHazard("door") }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
          Button("Stairs here") { guide.markHazard("stairs") }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
        }
        HStack {
          Button("Person crosses here") { guide.markPerson() }
            .buttonStyle(.borderedProminent)
            .tint(.purple)
          Button("Undo last mark") { guide.undoMark() }
            .buttonStyle(.bordered)
            .tint(.white)
        }
        Button("Finish and save route") { guide.finishTeaching() }
          .buttonStyle(.bordered)
          .tint(.green)
      case .guiding:
        Button("Stop route") { controller.stop() }
          .buttonStyle(.bordered)
          .tint(.red)
      case .idle:
        HStack {
          Button("Teach route") { guide.startTeaching() }
            .buttonStyle(.bordered)
            .tint(.white)
          Button("Guide me there") {
            controller.startRoute(guide.routeName, asked: "Guide me to the \(guide.routeName)")
          }
          .buttonStyle(.bordered)
          .tint(.white)
        }
      }
      if !guide.status.isEmpty {
        Text(guide.status).font(.caption.monospaced()).foregroundStyle(.yellow)
      }
    }
    .padding(10)
    .background(.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
  }
}
