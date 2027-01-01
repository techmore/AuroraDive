import QtQuick
import org.kde.layershell as Layer

Window {
    id: root
    property string phase: "idle"
    property string caption: ""
    readonly property bool listening: phase === "listening"
    readonly property color accent: phase === "error" ? "#ff987e" :
                                    phase === "working" ? "#b9baff" : "#5aefcc"
    width: 600
    height: 134
    color: "transparent"
    visible: phase !== "idle"
    flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    Layer.Window.scope: "auroradive-mic"
    Layer.Window.layer: Layer.Window.LayerOverlay
    Layer.Window.anchors: Layer.Window.AnchorBottom
    Layer.Window.exclusionZone: 0
    Layer.Window.keyboardInteractivity: Layer.Window.KeyboardInteractivityNone
    Layer.Window.activateOnShow: false
    Layer.Window.wantsToBeOnActiveScreen: true

    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        visible: root.listening && root.caption.length > 0
        y: 6
        width: preview.width + 32
        height: 38
        radius: 15
        color: "#f4101928"
        border.color: "#4766d6c5"
        Text {
            id: preview
            anchors.centerIn: parent
            width: Math.min(implicitWidth, root.width - 48)
            text: root.caption
            textFormat: Text.PlainText
            elide: Text.ElideLeft
            maximumLineCount: 1
            color: "#f1faff"
            font.pixelSize: 16
        }
    }

    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 54
        width: content.width + 36
        height: 46
        radius: 23
        color: "#f4101928"
        border.color: Qt.alpha(root.accent, 0.48)

        Row {
            id: content
            anchors.centerIn: parent
            spacing: 11

            Canvas {
                id: glyph
                width: 22
                height: 22
                anchors.verticalCenter: parent.verticalCenter
                property string phase: root.phase
                onPhaseChanged: requestPaint()
                onPaint: {
                    const c = getContext("2d")
                    c.clearRect(0, 0, width, height)
                    c.strokeStyle = root.accent
                    c.fillStyle = root.accent
                    c.lineWidth = 2
                    c.lineCap = "round"
                    c.lineJoin = "round"
                    c.beginPath()
                    if (phase === "copied" || phase === "pasted") {
                        c.moveTo(3, 11); c.lineTo(9, 17); c.lineTo(19, 5)
                    } else if (phase === "error") {
                        c.arc(11, 11, 9, 0, 2 * Math.PI)
                        c.moveTo(11, 6); c.lineTo(11, 12)
                        c.moveTo(11, 16); c.lineTo(11, 16.1)
                    } else {
                        c.roundedRect(7.5, 1, 7, 12, 3.5, 3.5)
                        c.fill()
                        c.beginPath()
                        c.arc(11, 9.5, 7, 0, Math.PI)
                        c.moveTo(11, 17); c.lineTo(11, 20)
                        c.moveTo(8, 20); c.lineTo(14, 20)
                    }
                    c.stroke()
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: ({listening: "Listening", working: "Transcribing…",
                        copied: "Copied", pasted: "Paste sent", error: "Check dictation"})[root.phase] || ""
                font.pixelSize: 15
                font.weight: Font.DemiBold
                color: "#f1faff"
            }

            Row {
                visible: root.listening
                anchors.verticalCenter: parent.verticalCenter
                height: 22
                spacing: 3
                Repeater {
                    model: 5
                    Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: 3
                        height: 5
                        radius: 1.5
                        color: root.accent
                        SequentialAnimation on height {
                            running: root.listening
                            loops: Animation.Infinite
                            NumberAnimation {
                                to: [11, 18, 22, 15, 10][index]
                                duration: [275, 195, 340, 245, 320][index]
                                easing.type: Easing.InOutSine
                            }
                            NumberAnimation { to: 5; duration: 245; easing.type: Easing.InOutSine }
                        }
                    }
                }
            }
        }
    }
}
