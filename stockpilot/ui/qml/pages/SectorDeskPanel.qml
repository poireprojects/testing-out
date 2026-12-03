import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic
import Sp 1.0

// Premarket sector agents on Overview: three research desks, the lead's decision, the day's result and the record.
Rectangle {
    id: root
    property var v: ({})
    signal navigate(int page)
    readonly property var desks: v.desks || []
    readonly property var lead: v.lead || ({})
    readonly property var res: v.result || ({})
    readonly property bool on: v.available === true && v.enabled === true

    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border
    implicitHeight: col.implicitHeight + 40

    function money(x) { return (x === null || x === undefined) ? "—" : Theme.signedMoney(x) }
    function px(x) { return (x === null || x === undefined) ? "—" : "$" + Number(x).toFixed(2) }
    function pct(x) { return (x === null || x === undefined) ? "—" : Theme.signedPct(x) }
    function esc(t) { return String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;") }
    function kindOf(s) { return s === "pick" ? "lime" : s === "pass" ? "neutral" : s === "researching" ? "info" : s === "late" || s === "unverified" || s === "missing" ? "warn" : "neutral" }

    ColumnLayout {
        id: col
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 20
        spacing: 14

        // ---------- header
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Icon { name: "ai"; size: 16; color: Theme.textDim }
            Txt { text: "premarket sector agents"; font.family: Theme.display; font.pixelSize: 15; font.weight: Font.Medium }
            Item { Layout.fillWidth: true }
            Pill { visible: root.on; text: "PAPER · SEPARATE PORTFOLIO"; kind: "info" }
            Pill {
                visible: root.on && (root.lead.fillsLabel || "") !== ""
                text: root.lead.fillsReal ? "ALPACA PAPER FILLS" : "FILLS SIMULATED AT QUOTE"
                kind: root.lead.fillsReal ? "lime" : "warn"
            }
            Pill { visible: !root.on; text: v.available === false ? "PAPER MODE ONLY" : "OFF"; kind: "neutral" }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Txt { text: v.headline || ""; font.family: Theme.display; font.pixelSize: 20; font.weight: Font.Medium; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            Txt { text: v.detail || ""; color: Theme.textDim; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; visible: text !== "" }
            Txt { text: v.researchNote || ""; color: Theme.amber; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; visible: text !== "" }
            Txt { text: v.lastError ? "last StarNet problem: " + v.lastError : ""; color: Theme.amber; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; visible: text !== "" && root.on }
        }
        RowLayout {
            visible: !root.on
            spacing: 10
            SpButton { visible: v.available === true; text: "turn on sector agents"; kind: "primary"; iconName: "arrowRight"; onClicked: app.setSectorAgents(true) }
            SpButton { text: "settings"; kind: "secondary"; onClicked: root.navigate(5) }
        }

        // ---------- the day's timeline
        Flow {
            visible: root.on && (v.timeline || []).length > 0
            Layout.fillWidth: true
            spacing: 8
            Txt { text: v.dayLabel || ""; color: Theme.textDim; font.pixelSize: 12; font.weight: Font.Medium; height: 20 }
            Pill { visible: v.earlyClose === true; text: "EARLY CLOSE"; kind: "warn" }
            Repeater {
                model: v.timeline || []
                delegate: Row {
                    spacing: 6
                    height: 20
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4; color: modelData.done ? Theme.lime : Theme.surface3; border.color: modelData.done ? Theme.lime : Theme.borderStrong }
                    Txt { anchors.verticalCenter: parent.verticalCenter; text: modelData.label + " " + modelData.time + (modelData.local !== modelData.time ? " (" + modelData.local + " your time)" : ""); font.pixelSize: 12; color: modelData.done ? Theme.text : Theme.textMuted }
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; visible: index < (v.timeline || []).length - 1; width: 14; height: 1; color: Theme.borderStrong }
                }
            }
        }
        Txt {
            visible: root.on && v.next !== undefined && !(v.isToday === true)
            text: v.next ? ("next: " + v.next.dayLabel + " · research " + v.next.research + " · briefs due " + v.next.deadline + " · lead decides at the open, " + v.next.open + (v.next.earlyClose ? " · early close " + v.next.close : "")) : ""
            color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        }

        // ---------- three desks
        GridLayout {
            id: deskGrid
            visible: root.on
            Layout.fillWidth: true
            readonly property int cols: root.width > 1000 ? 3 : 1
            columns: cols
            columnSpacing: 12
            rowSpacing: 12
            Repeater {
                model: root.desks
                delegate: DeskCard {
                    Layout.alignment: Qt.AlignTop
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    d: modelData
                }
            }
        }

        // ---------- lead + result
        RowLayout {
            visible: root.on && v.day !== undefined && v.day !== ""
            Layout.fillWidth: true
            spacing: 12
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredWidth: 3
                Layout.alignment: Qt.AlignTop
                radius: 14; color: Theme.surface2
                implicitHeight: leadCol.implicitHeight + 28
                ColumnLayout {
                    id: leadCol
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Txt { text: "lead agent"; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Txt { text: "api-stockpilot-lead"; color: Theme.textMuted; font.pixelSize: 11 }
                        Item { Layout.fillWidth: true }
                        Pill { text: (root.lead.statusText || "waiting").toUpperCase(); kind: root.lead.status === "executed" && (root.lead.buys || []).length ? "lime" : root.lead.status === "sent" ? "info" : "neutral"; fontSize: 10 }
                    }
                    Txt { visible: (root.lead.summary || "") !== ""; text: root.lead.summary || ""; font.pixelSize: 13; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    Txt { visible: (root.lead.note || "") !== ""; text: root.lead.note || ""; color: Theme.amber; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    Repeater {
                        model: root.lead.buys || []
                        delegate: ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 10
                                Txt { text: modelData.symbol; font.family: Theme.display; font.pixelSize: 17; font.weight: Font.Bold }
                                Pill { text: modelData.status === "closed" ? "CLOSED" : modelData.status === "open" ? "HOLDING" : modelData.status === "not_filled" ? "NOT FILLED" : modelData.status === "pending_exit" ? "SELLING" : "BUYING"; kind: modelData.status === "not_filled" ? "warn" : modelData.status === "open" ? "hold" : "neutral"; fontSize: 10 }
                                Txt {
                                    text: modelData.entry ? (Theme.fixed(modelData.qty, 4) + " sh · bought " + root.px(modelData.entry) + " at " + modelData.entryAt
                                          + (modelData.exit ? " → sold " + root.px(modelData.exit) + " at " + modelData.exitAt : (modelData.stop ? " · stop " + root.px(modelData.stop) + " · target " + root.px(modelData.target) : "")))
                                          : ("$" + Number(modelData.dollars || modelData.asked || 0).toFixed(2) + " planned")
                                    color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                                }
                                Txt { visible: modelData.pnl !== null && modelData.pnl !== undefined; text: root.money(modelData.pnl); color: Theme.pnlColor(modelData.pnl || 0); font.family: Theme.display; font.pixelSize: 16 }
                            }
                            Txt { text: modelData.reason; color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                            Txt { visible: (modelData.exitReason || "") !== "" || (modelData.sizeNote || "") !== "" || (modelData.note || "") !== ""
                                  text: [modelData.exitReason ? "exit: " + modelData.exitReason : "", modelData.sizeNote || "", modelData.status === "not_filled" || modelData.status === "pending_entry" || /^(waiting|partly sold|close-out waiting|sale not filled)/.test(modelData.note || "") ? (modelData.note || "") : "", modelData.fees !== undefined && modelData.status === "closed" ? "fees " + root.px(modelData.fees) + " · spread paid " + root.px(modelData.spread) : ""].filter(function(x) { return x !== "" }).join(" · ")
                                  color: Theme.textMuted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                        }
                    }
                    Repeater {
                        model: root.lead.passed || []
                        delegate: Txt {
                            text: "passed on " + modelData.symbol + ": " + modelData.reason
                            color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredWidth: 2
                Layout.alignment: Qt.AlignTop
                radius: 14; color: Theme.surface2
                implicitHeight: resCol.implicitHeight + 28
                ColumnLayout {
                    id: resCol
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
                    spacing: 6
                    RowLayout {
                        Txt { text: root.res.final ? "today's result" : "today so far"; font.pixelSize: 14; font.weight: Font.DemiBold }
                        Item { Layout.fillWidth: true }
                        Txt { visible: !root.res.final; text: "final after the close"; color: Theme.textMuted; font.pixelSize: 11 }
                    }
                    Repeater {
                        model: [
                            { k: "sector portfolio, after spread and fees" + (root.res.deployedUsd ? " ($" + Number(root.res.deployedUsd).toFixed(2) + " invested)" : ""), v: root.money(root.res.tradingUsd) + (root.res.tradingPct !== null && root.res.tradingPct !== undefined ? "  " + Theme.signedPct(root.res.tradingPct) : ""), n: root.res.tradingUsd, big: true },
                            { k: root.res.modelKnown ? "model cost (" + (root.res.tokens || 0) + " tokens)" : "model cost (" + (root.res.tokens || 0) + " tokens, price not set)", v: root.res.modelKnown ? "−$" + Number(root.res.modelCostUsd || 0).toFixed(4) : "unknown", n: 0, hide: !root.res.final },
                            { k: "sector portfolio, net of model cost", v: root.res.modelKnown ? root.money(root.res.netUsd) : "—", n: root.res.netUsd, hide: !root.res.final },
                            { k: "same-sector comparison (" + (root.res.baselineLabel || "fixed at decision time") + ", same dollars and times)", v: root.money(root.res.baselineUsd) + (root.res.baselinePct !== null && root.res.baselinePct !== undefined ? "  " + Theme.signedPct(root.res.baselinePct) : ""), n: root.res.baselineUsd, hide: !root.res.final },
                            { k: "existing scanner (" + (root.res.scannerTrades || 0) + " trades, after its AI cost)", v: root.money(root.res.scannerNetUsd), n: root.res.scannerNetUsd, hide: !root.res.final }
                        ]
                        delegate: RowLayout {
                            visible: !modelData.hide
                            Layout.fillWidth: true
                            Txt { text: modelData.k; color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                            Txt { text: modelData.v; color: modelData.v === "—" || modelData.v === "unknown" ? Theme.textMuted : Theme.pnlColor(modelData.n || 0); font.family: Theme.display; font.pixelSize: modelData.big ? 18 : 14 }
                        }
                    }
                    Txt {
                        visible: root.res.final === true
                        text: "spread paid " + root.px(root.res.spreadUsd) + " · fees " + root.px(root.res.feesUsd) + " · " + (root.res.fillsLabel || "")
                        color: Theme.textMuted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
                    Txt {
                        text: v.portfolio ? ("sector portfolio " + Theme.money(v.portfolio.equity) + " (started " + Theme.money(v.portfolio.start) + ")"
                              + (v.totals && v.totals.days > 0 ? " · " + v.totals.days + " day" + (v.totals.days === 1 ? "" : "s") + ": agents " + root.money(v.totals.trading) + " · scanner " + root.money(v.totals.scanner) + " · comparison " + root.money(v.totals.baseline) : "")) : ""
                        color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    }
                }
            }
        }

        // ---------- which agents find good trades
        ColumnLayout {
            visible: root.on && (v.history || []).length > 0
            Layout.fillWidth: true
            spacing: 6
            SectionLabel { text: "record" }
            GridLayout {
                Layout.fillWidth: true
                columns: 7
                columnSpacing: 14
                rowSpacing: 4
                Repeater {
                    model: ["desk", "days", "picks", "passes", "missed deadline", "pick vs its sector", "bought → result"]
                    delegate: Txt { text: modelData; color: Theme.textMuted; font.pixelSize: 11 }
                }
                Repeater {
                    model: v.agents || []
                    delegate: Repeater {
                        model: [
                            modelData.name,
                            String(modelData.days),
                            String(modelData.picks),
                            String(modelData.passes),
                            String(modelData.no_brief) + (modelData.late ? " (" + modelData.late + " late)" : ""),
                            modelData.scored ? ("beat " + modelData.beat + "/" + modelData.scored + " · avg " + Theme.signedPct(modelData.avg_pick_pct)) : "—",
                            modelData.bought ? (modelData.bought + " · " + Theme.signedMoney(modelData.bought_usd)) : "—"
                        ]
                        delegate: Txt { text: modelData; font.pixelSize: 12; color: index === 0 ? Theme.text : Theme.textDim }
                    }
                }
            }
            GridLayout {
                Layout.fillWidth: true
                Layout.topMargin: 6
                columns: 6
                columnSpacing: 14
                rowSpacing: 4
                Repeater {
                    model: ["day", "semis · banks · airlines", "bought", "agents", "comparison", "scanner"]
                    delegate: Txt { text: modelData; color: Theme.textMuted; font.pixelSize: 11 }
                }
                Repeater {
                    model: (v.history || []).slice(0, 8)
                    delegate: Repeater {
                        property var h: modelData
                        model: [h.dayLabel, h.calls, h.bought, root.money(h.tradingUsd), root.money(h.baselineUsd), root.money(h.scannerNetUsd)]
                        delegate: Txt { text: modelData; font.pixelSize: 12; color: index >= 3 && modelData !== "—" ? Theme.pnlColor(modelData.indexOf("−") === 0 ? -1 : 1) : Theme.textDim }
                    }
                }
            }
        }
    }

    component DeskCard: Rectangle {
        property var d: ({})
        radius: 14
        color: Theme.surface2
        border.color: d.status === "pick" ? Qt.rgba(0.784, 1, 0.235, 0.35) : "transparent"
        implicitHeight: dc.implicitHeight + 28
        ColumnLayout {
            id: dc
            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 14
            spacing: 7
            Flow {
                Layout.fillWidth: true
                spacing: 8
                Txt { text: d.name || ""; font.pixelSize: 14; font.weight: Font.DemiBold }
                Pill { text: (d.statusText || "").toUpperCase(); kind: root.kindOf(d.status); fontSize: 10 }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: d.companies || []
                    delegate: Rectangle {
                        radius: 8; color: Theme.surface3
                        implicitHeight: 22; implicitWidth: cr.implicitWidth + 12
                        Row {
                            id: cr; anchors.centerIn: parent; spacing: 4
                            Txt { text: modelData.symbol; font.pixelSize: 11; font.weight: Font.DemiBold; color: d.symbol === modelData.symbol ? Theme.lime : Theme.text }
                            Txt { visible: modelData.move !== null && modelData.move !== undefined; text: Theme.signedPct(modelData.move || 0); font.pixelSize: 11; color: Theme.pnlColor(modelData.move || 0) }
                        }
                    }
                }
            }
            Txt { text: d.agent + (d.agentName ? " · on " + d.agentName : "") + (d.tokens ? " · " + d.tokens + " tokens" : ""); color: Theme.textMuted; font.pixelSize: 10; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            // the pick
            RowLayout {
                visible: d.decision === "PICK"
                Layout.fillWidth: true
                spacing: 10
                Txt { text: d.symbol || ""; font.family: Theme.display; font.pixelSize: 22; font.weight: Font.Bold; color: d.status === "pick" ? Theme.lime : Theme.textDim; Layout.alignment: Qt.AlignTop }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Txt { text: "highest price " + root.px(d.maxEntry) + (d.stopPct ? " · stop " + d.stopPct + "%" : "") + (d.confidence !== null && d.confidence !== undefined ? " · confidence " + Math.round(d.confidence * 100) + "%" : ""); font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                    Txt { text: "moved " + root.pct(d.hostMovePct) + " premarket (StockPilot's feed)" + (d.alreadyMoved ? " · agent: " + d.alreadyMoved : ""); color: Theme.textDim; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
                }
            }
            Txt { visible: (d.whatChanged || "") !== ""; text: (d.decision === "PASS" ? "" : "what changed: ") + (d.whatChanged || ""); font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; maximumLineCount: 5 }
            RowLayout {
                visible: (d.scope || "") !== "" && d.scope !== "none"
                Layout.fillWidth: true
                spacing: 6
                Pill { text: d.scope === "group" ? "WHOLE GROUP" : "ONE COMPANY"; kind: d.scope === "group" ? "info" : "neutral"; fontSize: 9 }
                Txt { text: (d.affected || []).join(", "); color: Theme.textMuted; font.pixelSize: 11; Layout.fillWidth: true; elide: Text.ElideRight }
            }
            Txt { visible: (d.whyRemains || "") !== ""; text: "why it may still work: " + (d.whyRemains || ""); color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; maximumLineCount: 4 }
            Txt {
                visible: (d.sourceUrl || "") !== ""
                Layout.fillWidth: true
                text: "source: <a href=\"" + root.esc(d.sourceUrl) + "\"><span style=\"color:" + Theme.lime + "\">" + root.esc(d.sourceTitle || d.sourceUrl) + "</span></a>" + (d.sourcePublished ? " · " + root.esc(d.sourcePublished) : "")
                textFormat: Text.RichText; linkColor: Theme.lime
                font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone
                onLinkActivated: (link) => Qt.openUrlExternally(link)
            }
            Txt { visible: d.status === "researching"; text: "checking overnight releases and filings, previous guidance, premarket prices and peer news; must brief by the deadline"; color: Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            Txt { visible: (d.detail || d.validationNote || "") !== "" && d.status !== "pick" && d.status !== "pass"; text: d.detail || d.validationNote || ""; color: Theme.amber; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            Txt { visible: (d.receivedAt || "") !== ""; text: "brief arrived " + d.receivedAt + " New York" + (d.responseMin ? " · " + d.responseMin + " min of research" : ""); color: Theme.textMuted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            // what the lead did with it
            Txt {
                visible: (d.leadChoice || "") !== ""
                text: d.leadChoice === "bought" ? "lead BOUGHT it: " + d.leadReason : d.leadChoice === "passed" ? "lead passed: " + d.leadReason : d.leadChoice === "lead_late" ? "the lead answered too late to trade" : d.leadChoice === "lead_failed" ? "the lead got no answer from StarNet" : d.leadChoice === "lead_skipped" ? "no lead decision (StockPilot wasn't running at the open)" : ""
                color: d.leadChoice === "bought" ? Theme.lime : Theme.textDim; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Txt {
                visible: d.position !== undefined && d.position !== null
                text: d.position ? (d.position.entry ? ("bought " + root.px(d.position.entry) + " " + d.position.entryAt + (d.position.status === "closed" ? " → sold " + root.px(d.position.exit) + " " + d.position.exitAt + " · " + root.money(d.position.pnl) : " · holding" + (/^(waiting|partly sold|close-out waiting)/.test(d.position.note || "") ? " · " + d.position.note : ""))) : "not filled: " + (d.position.note || "")) : ""
                color: d.position && d.position.pnl !== null && d.position.pnl !== undefined ? Theme.pnlColor(d.position.pnl) : Theme.textDim
                font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Txt {
                visible: d.shadowPct !== null && d.shadowPct !== undefined
                text: "pick from the decision to the close-out " + root.pct(d.shadowPct) + " vs its sector " + root.pct(d.basketPct)
                color: Theme.textDim; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
            Txt { text: "record: " + (d.record || ""); color: Theme.textMuted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        }
    }
}
