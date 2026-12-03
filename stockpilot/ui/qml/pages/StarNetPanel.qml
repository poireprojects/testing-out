import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import Sp 1.0

// StarNet news check (shadow): did reading company news before a paper buy help?
ColumnLayout {
    id: root
    property var summary: ({})
    property var rows: []
    property var status: ({})
    spacing: 10

    function money(v) { return (v < 0 ? "−$" : "$") + Math.abs(v || 0).toFixed(2) }
    function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;") }
    function verdictKind(v) { return v === "SKIP" ? "sell" : v === "KEEP" ? "lime" : v === "…" ? "info" : "neutral" }

    Txt {
        Layout.fillWidth: true
        visible: (root.summary.candidates || 0) > 0
        text: root.summary.headline || ""
        color: (root.summary.lateShare || 0) > 0.5 ? Theme.amber : Theme.text
        font.pixelSize: 13; font.weight: Font.Medium; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    // the comparison against simply taking every original paper trade
    GridLayout {
        Layout.fillWidth: true
        visible: (root.summary.candidates || 0) > 0
        columns: 4
        columnSpacing: 16
        rowSpacing: 6
        Repeater {
            model: [
                { k: "usable answers that arrived before the paper entry", v: (root.summary.usableInTime || 0) + " of " + (root.summary.candidates || 0) },
                { k: "late answers (after the entry filled)", v: (root.summary.late || 0) + (root.summary.lateShare !== null && root.summary.lateShare !== undefined ? " · " + Math.round(root.summary.lateShare * 100) + "%" : "") },
                { k: "losses avoided by in-time SKIPs", v: root.money((root.summary.skipInTime || {}).lossesAvoided) },
                { k: "winning profits in-time SKIPs would miss", v: root.money((root.summary.skipInTime || {}).winsMissed) },
                { k: (root.summary.costUnknownCount || 0) > 0 ? "research cost known + " + root.summary.costUnknownCount + " request(s) with unknown cost" : "research cost", v: root.money(root.summary.costKnownUsd) + ((root.summary.costUnknownCount || 0) > 0 ? " + ?" : "") },
                { k: (root.summary.costUnknownCount || 0) > 0 ? "net vs taking every original trade, before unknown cost" : "net vs taking every original trade, after cost", v: root.money(root.summary.netAfterKnownCost) },
                { k: "late SKIPs, had they arrived in time (" + ((root.summary.skipLate || {}).count || 0) + ")", v: root.money((root.summary.skipLate || {}).net) },
                { k: "median answer time", v: root.summary.medianResponseSeconds !== null && root.summary.medianResponseSeconds !== undefined ? Math.round(root.summary.medianResponseSeconds) + " s" : "—" }
            ]
            delegate: ColumnLayout {
                spacing: 0
                Layout.preferredWidth: (root.width - 48) / 4
                Layout.alignment: Qt.AlignTop
                Txt { text: modelData.v; font.family: Theme.display; font.pixelSize: 15; font.weight: Font.Medium }
                Txt { text: modelData.k; color: Theme.textMuted; font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true }
            }
        }
    }
    Txt {
        Layout.fillWidth: true
        visible: (root.summary.candidates || 0) > 0
        text: "verdicts: " + ((root.summary.verdicts || {}).KEEP || 0) + " KEEP · " + ((root.summary.verdicts || {}).SKIP || 0) + " SKIP · "
              + ((root.summary.verdicts || {}).UNKNOWN || 0) + " UNKNOWN · " + (root.summary.noAnswer || 0) + " no answer · "
              + (root.summary.notSent || 0) + " not sent · " + (root.summary.waiting || 0) + " waiting. in time = the answer arrived before the paper entry filled. "
              + "orders are never changed: this only measures what a filter would have done."
        color: Theme.textMuted; font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Txt {
        Layout.fillWidth: true
        visible: (root.status.lastError || "") !== ""
        text: "last StarNet problem: " + root.status.lastError
        color: Theme.amber; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }

    ListView {
        id: list
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 8
        model: root.rows
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Theme.borderStrong } }
        delegate: Rectangle {
            width: list.width - 8
            height: col.implicitHeight + 22
            radius: 12
            color: Theme.surface2
            ColumnLayout {
                id: col
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                anchors.margins: 11
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Txt { text: modelData.symbol; font.family: Theme.display; font.pixelSize: 15; font.weight: Font.Bold }
                    Pill { text: modelData.verdict; kind: root.verdictKind(modelData.verdict) }
                    Pill { visible: modelData.test; text: "TEST"; kind: "info" }
                    Pill {
                        visible: !modelData.test
                        text: modelData.timingText
                        kind: modelData.timing === "in_time" ? "lime" : modelData.timing === "late" ? "warn" : "neutral"
                    }
                    Item { Layout.fillWidth: true }
                    Txt {
                        visible: modelData.hasPnl
                        text: "trade " + root.money(modelData.pnl)
                        color: modelData.pnl >= 0 ? Theme.lime : Theme.coral; font.pixelSize: 12; font.weight: Font.DemiBold
                    }
                    Txt { visible: !modelData.hasPnl && !modelData.test; text: modelData.outcome === "open" ? "trade open" : modelData.outcome === "not_entered" ? "not bought" : ""; color: Theme.textMuted; font.pixelSize: 12 }
                }
                Txt { text: modelData.strategy + " · decided " + modelData.decisionText + " ET" + (modelData.reused ? " · shares an earlier answer" : ""); color: Theme.textMuted; font.pixelSize: 11 }
                Txt { visible: modelData.reason !== ""; text: modelData.reason; font.pixelSize: 13; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true; lineHeight: 1.2 }
                Txt { visible: modelData.note !== ""; text: modelData.note; color: Theme.amber; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true }
                Txt {
                    visible: modelData.sourceUrl !== ""
                    Layout.fillWidth: true
                    text: "<a href=\"" + root.esc(modelData.sourceUrl) + "\"><span style=\"color:" + Theme.lime + "\">" + root.esc(modelData.sourceTitle || modelData.sourceUrl) + "</span></a>"
                          + (modelData.sourceTime !== "" ? " · published " + modelData.sourceTime + " ET" : "")
                    textFormat: Text.RichText
                    linkColor: Theme.lime
                    font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    onLinkActivated: (link) => Qt.openUrlExternally(link)
                }
                Txt {
                    text: (modelData.responseSeconds >= 0 ? "answered in " + Math.round(modelData.responseSeconds) + " s · " : "")
                          + (modelData.tokens > 0 ? modelData.tokens + " tokens · " : "") + modelData.costText
                    color: Theme.textMuted; font.pixelSize: 11
                }
            }
        }
    }
    EmptyState {
        Layout.alignment: Qt.AlignHCenter
        visible: root.rows.length === 0
        icon: "ai"
        title: root.status.enabled ? "no paper buys checked yet" : "StarNet news check is off"
        message: root.status.enabled ? "each paper buy (one per ticker per day) is sent to StarNet in the background; answers show up here."
                                     : "turn it on in settings → StarNet news check. it runs in paper mode only and never changes an order."
    }
}
