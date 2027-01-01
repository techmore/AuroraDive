import QtQuick
import org.kde.layershell as Layer

Window {
    id: root
    readonly property string ring: overlayRing
    readonly property var bounds: ring.split(",").map(Number)
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    Layer.Window.scope: "auroradive"
    Layer.Window.layer: Layer.Window.LayerOverlay
    Layer.Window.anchors: Layer.Window.AnchorLeft | Layer.Window.AnchorRight |
                          Layer.Window.AnchorTop | Layer.Window.AnchorBottom
    Layer.Window.exclusionZone: -1
    Layer.Window.keyboardInteractivity: Layer.Window.KeyboardInteractivityNone
    Layer.Window.activateOnShow: false
    Layer.Window.wantsToBeOnActiveScreen: !outputScreen
    Layer.Window.screen: outputScreen
    Component.onCompleted: show()

    Item {
        anchors.fill: parent
        opacity: 0
        SequentialAnimation on opacity {
            NumberAnimation { to: 1; duration: 115 }
            PauseAnimation { duration: 2850 }
            NumberAnimation { to: 0; duration: 185 }
            ScriptAction { script: Qt.quit() }
        }

        Rectangle {
            visible: root.ring !== "none"
            x: root.bounds.length === 4 ? root.bounds[0] - 7 : (parent.width - width) / 2
            y: root.bounds.length === 4 ? root.bounds[1] - 7 : (parent.height - height) / 2
            width: root.bounds.length === 4 ? root.bounds[2] + 14 : 100
            height: root.bounds.length === 4 ? root.bounds[3] + 14 : 100
            radius: height / 2
            color: "transparent"
            border.color: "#0b203e"
            border.width: 5
            Rectangle {
                anchors.fill: parent
                anchors.margins: 1
                radius: parent.radius
                color: "transparent"
                border.color: "#56f4d1"
                border.width: 3
            }
        }

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            y: 64
            width: label.width + 48
            height: label.height + 28
            radius: 18
            color: "#f2122033"
            border.color: "#5567efd2"
            Text {
                id: label
                anchors.centerIn: parent
                text: overlayMessage
                textFormat: Text.PlainText
                color: "#effffa"
                font.pixelSize: 20
                font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter
                width: Math.min(implicitWidth, root.width * 0.75)
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
            }
        }
    }
}
