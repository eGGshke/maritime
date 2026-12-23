import QtQuick 2.12

Rectangle {
  id: panel
  property int held: 0
  property int leftN: 0
  property int rightN: 0
  color: "#142431"
  radius: 5
  Row {
    anchors.centerIn: parent
    spacing: 5
    Repeater {
      model: ["W", "A", "S", "D"]
      Rectangle {
        property bool pressed: (panel.held & (1 << index)) !== 0
        width: 23
        height: 24
        radius: 4
        color: pressed ? "#50e4c4" : "#304655"
        Text {
          anchors.centerIn: parent
          text: modelData
          color: parent.pressed ? "#092530" : "#ecf6ff"
          font.pixelSize: 13
          font.bold: true
        }
      }
    }
    Text {
      anchors.verticalCenter: parent.verticalCenter
      text: panel.held ? "  Л " + panel.leftN + " Н     П " + panel.rightN + " Н"
                       : "  Пробел  ·  сброс тяги"
      color: panel.held ? "#70e8cf" : "#c0d8e6"
      font.pixelSize: 13
      width: 152
    }
  }
}
