import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import Sp 1.0

// The daily trend trader on Overview (read-only). The trader itself runs in the cloud once a day on the paper
// account; this card shows what the rule says now, what the account holds of the six ETFs, and the account vs VOO.
Rectangle {
    id: root
    property var v: ({})
    readonly property var rows: v.rows || []

    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border
    implicitHeight: col.implicitHeight + 40

    function px(x) { return (x === null || x === undefined) ? "—" : "$" + Number(x).toFixed(2) }
    function pct(x) { return (x === null || x === undefined) ? "—" : Theme.signedPct(x * 100, 1) }

    ColumnLayout {
        id: col
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 20
        spacing: 14

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Icon { name: "performance"; size: 16; color: Theme.textDim }
            Txt { text: "daily trader"; font.family: Theme.display; font.pixelSize: 15; font.weight: Font.Medium }
            Item { Layout.fillWidth: true }
            Pill { text: "PAPER · ONCE A DAY, " + (v.runTime || "") + " ET"; kind: "info" }
            Pill { text: "RULES ONLY"; kind: "neutral" }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Txt { text: v.headline || ""; font.family: Theme.display; font.pixelSize: 20; font.weight: Font.Medium; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            Txt { text: v.detail || ""; color: Theme.textDim; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; visible: text !== "" }
            Txt { text: v.warning || ""; color: Theme.amber; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; visible: text !== "" }
        }

        // ---------- the account against VOO bought and held since the first run
        RowLayout {
            visible: v.available === true
            Layout.fillWidth: true
            spacing: Theme.gap
            StatTile {
                Layout.fillWidth: true
                label: "paper account"
                valueText: Theme.money(v.equity)
                sub: "since " + (v.startDate || "") + ": " + Theme.signedMoney(v.pnl)
            }
            StatTile {
                Layout.fillWidth: true
                label: "VOO held instead"
                valueText: Theme.money(v.benchmark)
                sub: "same money, bought " + (v.startDate || "")
            }
            StatTile {
                Layout.fillWidth: true
                label: "trader vs VOO"
                valueText: Theme.signedMoney(v.vsBenchmark)
                valueColor: Theme.pnlColor(v.vsBenchmark)
                sub: "judged on " + (v.reviewDate || "")
            }
        }

        // ---------- the six ETFs against their 100-day average
        GridLayout {
            visible: root.rows.length > 0
            Layout.fillWidth: true
            columns: 7
            columnSpacing: 14
            rowSpacing: 4
            Repeater {
                model: ["ETF", "price", "100-day avg", "vs avg", "20 days", "trend", "held → target"]
                delegate: Txt { text: modelData; color: Theme.textMuted; font.pixelSize: 11 }
            }
            Repeater {
                model: root.rows
                delegate: Repeater {
                    readonly property var r: modelData
                    model: [
                        r.symbol + "  " + r.name,
                        root.px(r.price),
                        root.px(r.sma100),
                        root.pct(r.vsSma),
                        root.pct(r.mom20),
                        r.symbol === "VOO" ? "benchmark" : (!r.known ? "no data" : (r.inTrend ? "UP · hold" : "down · cash")),
                        r.symbol === "VOO" ? "" : (Theme.money(r.held, 0) + " → " + Theme.money(r.target, 0))
                    ]
                    delegate: Txt {
                        text: modelData
                        font.pixelSize: 12
                        color: index === 0 ? Theme.text
                             : (index === 5 && modelData.indexOf("UP") === 0 ? Theme.lime : Theme.textDim)
                    }
                }
            }
        }

        Txt {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            elide: Text.ElideNone
            color: Theme.textMuted
            font.pixelSize: 11
            text: "A fixed rule, run in the cloud every weekday at " + (v.runTime || "") + " New York time on the Alpaca paper "
                  + "account: hold the ETFs whose price is above their 100-day average, in equal amounts, and keep the rest in "
                  + "cash. Trades only when a trend flips. This card only shows it; the app never places its orders."
        }
    }
}
