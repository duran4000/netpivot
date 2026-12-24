<template>
  <div ref="fsRoot" class="topology-view" :class="{ 'fs-mode': fsMode }">
    <div v-if="displayGraph" class="toolbar-card card card-pad">
      <div class="topo-toolbar-row">
        <div class="topo-toolbar-group">
          <el-radio-group v-model="layout" size="small">
            <el-radio-button value="LR" title="横向层次布局（自动分层，减少连线交叉）">横向</el-radio-button>
            <el-radio-button value="TB" title="纵向层次布局（自动分层，减少连线交叉）">纵向</el-radio-button>
          </el-radio-group>
          <el-button size="small" @click="autoLayout">自动布局</el-button>
          <el-select v-model="edgeStyle" size="small" style="width: 132px" title="连线样式">
            <el-option label="连线：纯曲线" value="curve" />
            <el-option label="连线：自动混用" value="auto" />
            <el-option label="连线：折线" value="orth" />
          </el-select>
          <span class="toolbar-divider"></span>
          <recent-search-input v-model="search" history-key="topology.devices.search" placeholder="搜索设备名称 / IP" clearable size="small" style="width: 220px"
            @keyup.enter="doSearch" @clear="doSearch" @select="doSearch()">
            <template #prefix><el-icon><Search /></el-icon></template>
          </recent-search-input>
          <el-button size="small" :icon="Search" @click="doSearch">搜索</el-button>
          <el-button size="small" :icon="QuestionFilled" title="查看操作帮助" @click="helpVisible = true">帮助</el-button>
        </div>
        <div class="topo-toolbar-group topo-toolbar-actions">
          <el-button size="small" :icon="FullScreen" :title="fsMode ? '退出全屏 (Esc)' : '全屏显示设备拓扑'" @click="toggleFullscreen">
            {{ fsMode ? '退出全屏' : '全屏' }}
          </el-button>
          <el-select v-model="selectedRun" size="small" placeholder="历史批次回溯" style="width: 180px" @change="onSelectRun">
            <el-option label="当前（最新解析）" value="" />
            <el-option v-for="r in timelineRuns" :key="r.id" :label="`${fmtTime(r.started_at)}${r.warning_count ? ' · ' + r.warning_count + ' 变更告警' : ''}`" :value="r.id" />
          </el-select>
          <el-button size="small" type="success" plain @click="openCompare">拓扑对比</el-button>
          <template v-if="canManage && !historyView">
            <el-button size="small" :loading="savingLayout" :disabled="groupByFloor" @click="saveLayout">保存布局</el-button>
            <el-button v-if="hasSavedLayout" size="small" text type="warning" @click="resetLayout">重置布局</el-button>
          </template>
          <el-dropdown @command="onExportCommand">
            <el-button type="primary" size="small" :icon="Download">
              导出 / 下载<el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="png">导出 PNG 图片</el-dropdown-item>
                <el-dropdown-item command="svg">导出 SVG 矢量图</el-dropdown-item>
                <el-dropdown-item command="graphml">下载 GraphML（yEd）</el-dropdown-item>
                <el-dropdown-item divided command="mermaid">查看 / 下载 Mermaid</el-dropdown-item>
                <el-dropdown-item v-if="canManage" command="llm">大模型生成 Mermaid</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
          <el-dropdown v-if="canManage" @command="onPushCommand">
            <el-button size="small" :icon="Promotion">推送<el-icon class="el-icon--right"><ArrowDown /></el-icon></el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="wecom">推送拓扑图到企业微信</el-dropdown-item>
                <el-dropdown-item command="remote">上传拓扑文件到远程服务器</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </div>
      <div class="topo-toolbar-row topo-toolbar-sub">
        <div class="topo-toolbar-group">
          <span class="topo-toolbar-label">显示选项</span>
          <el-checkbox v-model="showUnmanaged">未纳管设备</el-checkbox>
          <el-checkbox v-model="showEdgeLabels">端口标签</el-checkbox>
          <el-checkbox v-model="groupByFloor" :disabled="Boolean(historyView)">按楼层分组</el-checkbox>
        </div>
        <el-tag v-if="currentRoot" size="small" type="primary" effect="plain" class="root-tag" title="网络拓扑与终端追踪均以该根设备为基准">
          ★ 根设备：{{ currentRoot.label || currentRoot.ip }}
        </el-tag>
      </div>
    </div>

    <div v-if="historyView" class="card timeline-banner">
      <div class="tb-left">
        <el-tag size="small" type="warning">历史快照</el-tag>
        <span><b>{{ fmtTime(historyView.run?.started_at) }}</b> · {{ historyView.run?.batch || '-' }} · 成功 {{ historyView.run?.success }}/{{ historyView.run?.devices }} 台</span>
        <el-tag v-if="historyView.is_latest" size="small" type="success" plain>最新批次</el-tag>
      </div>
      <div v-if="historyView.diff" class="tb-diff">
        <span class="diff-chip add">新增节点 {{ historyView.diff.nodes_added.length }}</span>
        <span class="diff-chip del">消失节点 {{ historyView.diff.nodes_removed.length }}</span>
        <span class="diff-chip add">新增链路 {{ historyView.diff.edges_added.length }}</span>
        <span class="diff-chip del">消失链路 {{ historyView.diff.edges_removed.length }}</span>
        <el-button link size="small" type="primary" @click="selectedRun = ''; onSelectRun('')">返回当前拓扑</el-button>
      </div>
      <div v-else class="muted">无可对比的上一批次拓扑</div>
    </div>

    <div v-if="compareResult && !historyView" class="card timeline-banner compare-banner">
      <div class="tb-left">
        <el-tag size="small" type="success">拓扑对比</el-tag>
        <span>基准 <b>{{ fmtTime(compareResult.from_run?.started_at) }}</b> → 对比 <b>{{ fmtTime(compareResult.to_run?.started_at) }}</b></span>
      </div>
      <div class="tb-diff">
        <span class="diff-chip add">新增节点 {{ compareResult.stats.nodes_added }}</span>
        <span class="diff-chip del">消失节点 {{ compareResult.stats.nodes_removed }}</span>
        <span class="diff-chip add">新增链路 {{ compareResult.stats.edges_added }}</span>
        <span class="diff-chip del">消失链路 {{ compareResult.stats.edges_removed }}</span>
        <el-button link size="small" type="primary" @click="compareDrawer.visible = true">查看明细</el-button>
        <el-button link size="small" type="info" @click="clearCompare">关闭对比</el-button>
      </div>
    </div>

    <div v-if="displayGraph" class="topo-body">
      <div class="card graph-wrap" v-loading="loading">
        <DeviceTopologyX6
          ref="graphRef"
          :graph="displayGraph"
          :layout="layout"
          :search="search"
          :show-unmanaged="showUnmanaged"
          :show-edge-labels="showEdgeLabels"
          :positions="savedPositions"
          :edge-style="edgeStyle"
          :group-by-floor="groupByFloor"
          :highlights="topoHighlights"
          :focus="false"
          show-minimap
          @select-node="onSelectNode"
          @select-edge="onSelectEdge"
          @device-action="onDeviceAction"
        />
        <div class="graph-legend">
          <span v-for="(label, role) in roleLabels" :key="role" class="legend-item">
            <i :style="{ background: roleColors[role] }"></i>{{ label }}
          </span>
          <span class="legend-item"><i class="unmanaged-dot"></i>未纳管</span>
          <span class="legend-tip">拖拽节点可调整位置，空白处拖动平移画布，Shift+拖动可框选多台设备，管理员可保存布局</span>
        </div>
      </div>
      <div class="card detail-panel">
        <template v-if="selectedNode">
          <div class="detail-title">
            <span class="detail-name">{{ selectedNode.label }}</span>
            <el-tag size="small" :type="selectedNode.managed ? 'success' : 'info'">
              {{ selectedNode.managed ? '已纳管' : '未纳管' }}
            </el-tag>
            <el-tag v-if="selectedNode.isRoot" size="small" type="primary" effect="dark">根设备</el-tag>
          </div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="IP">{{ selectedNode.ip || '-' }}</el-descriptions-item>
            <el-descriptions-item v-if="selectedNode.attachedIps && selectedNode.attachedIps.length" label="附属 IP">
              <span class="mono">{{ selectedNode.attachedIps.join('、') }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="角色">
              <el-tag size="small" :color="roleColors[selectedNode.role]" effect="dark" style="border: none; color: #111">
                {{ roleLabels[selectedNode.role] || selectedNode.role }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="厂商">{{ selectedNode.vendor || '-' }}</el-descriptions-item>
            <el-descriptions-item label="型号">{{ selectedNode.model || '-' }}</el-descriptions-item>
            <el-descriptions-item label="链路数量">{{ neighborEdges.length }}</el-descriptions-item>
          </el-descriptions>
          <div class="action-col">
            <el-button v-if="selectedNode.managed && selectedNode.ip" size="small" plain type="primary" @click="goTerminal(selectedNode.ip)">
              在终端追踪中查询该 IP
            </el-button>
            <el-button v-if="selectedNode.ip" size="small" plain @click="goIpam(selectedNode.ip)">查看该 IP 台账</el-button>
            <el-button v-if="selectedNode.managed && selectedNode.ip" size="small" plain @click="goPorts(selectedNode.ip)">
              打开设备端口面板
            </el-button>
            <el-button v-if="selectedNode.ip" size="small" plain @click="goDiagnose(selectedNode.ip)">一键排障诊断</el-button>
            <el-button size="small" type="warning" plain :loading="impactLoading" @click="simulateNode(selectedNode)">
              {{ impactResult ? '重新单点模拟' : '单点宕机模拟' }}
            </el-button>
            <el-button v-if="canManage && selectedNode.managed && selectedNode.ip && !selectedNode.isRoot"
              size="small" plain type="primary" :loading="rootSaving" @click="setRootDevice(selectedNode.ip)">
              设为网络根设备
            </el-button>
            <el-button v-if="canManage && selectedNode.isRoot"
              size="small" plain :loading="rootSaving" @click="setRootDevice('')">
              取消网络根设备
            </el-button>
          </div>

          <template v-if="impactResult">
            <div class="impact-box" :class="{ safe: impactResult.summary.affected_total === 0 }">
              <div class="impact-title">
                <el-tag size="small" type="danger">单点故障模拟</el-tag>
                <el-button link size="small" type="info" @click="clearImpact">清除</el-button>
              </div>
              <div class="impact-msg">{{ impactResult.summary.message }}</div>
              <div class="impact-stats">
                <div><b>{{ impactResult.summary.affected_total }}</b><span>受影响节点</span></div>
                <div><b>{{ impactResult.summary.affected_managed }}</b><span>纳管设备</span></div>
                <div><b>{{ impactResult.summary.affected_edges }}</b><span>受影响链路</span></div>
                <div><b>{{ impactResult.summary.estimated_terminals }}</b><span>终端估算</span></div>
              </div>
              <div v-if="impactResult.affected_nodes.length" class="impact-list">
                <div v-for="n in impactResult.affected_nodes" :key="n.id" class="impact-node" @click="selectNodeById(n.id)">
                  <span :style="{ background: roleColors[n.role] || '#adb5bd' }" class="in-dot"></span>
                  <span class="in-name ellipsis">{{ n.label }}</span>
                  <span class="mono muted">{{ n.ip }}</span>
                </div>
              </div>
            </div>
          </template>

          <div class="detail-sub">邻居与端口</div>
          <div class="neighbor-list">
            <div v-for="e in neighborEdges" :key="e.id" class="neighbor-item" @click="selectNodeById(otherId(e))">
              <div class="neighbor-name">{{ nodeName(otherId(e)) }}</div>
              <div class="neighbor-port mono">
                {{ shortPort(minePort(e)) }} ⇄ {{ shortPort(otherPort(e)) }}
                <el-tag v-if="e.aggregated" size="small" type="info">并行×{{ e.parallelCount }}</el-tag>
              </div>
            </div>
            <div v-if="!neighborEdges.length" class="muted">暂无 LLDP 邻居</div>
          </div>
        </template>
        <template v-else-if="selectedEdge">
          <div class="detail-title"><span class="detail-name">链路详情</span></div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="源设备">{{ nodeName(selectedEdge.source) }}</el-descriptions-item>
            <el-descriptions-item label="源端口">{{ selectedEdge.sourcePort || '-' }}</el-descriptions-item>
            <el-descriptions-item label="目的设备">{{ nodeName(selectedEdge.target) }}</el-descriptions-item>
            <el-descriptions-item label="目的端口">{{ selectedEdge.targetPort || '-' }}</el-descriptions-item>
            <el-descriptions-item label="双向确认">
              <el-tag size="small" :type="selectedEdge.mutual ? 'success' : 'warning'">{{ selectedEdge.mutual ? '双向' : '单向' }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="并行链路">{{ selectedEdge.parallelCount }}</el-descriptions-item>
            <el-descriptions-item v-if="selectedEdge.manual" label="链路类型">
              <el-tag size="small" :type="selectedEdge.linkType === 'manual' || selectedEdge.kind === 'manual' ? 'primary' : 'warning'" effect="plain">
                {{ selectedEdge.linkType === 'manual' || selectedEdge.kind === 'manual' ? '手工链路' : '补充链路' }}
              </el-tag>
              {{ selectedEdge.transportLabel }}
              <span v-if="selectedEdge.circuitNo" class="muted"> · 电路 {{ selectedEdge.circuitNo }}</span>
            </el-descriptions-item>
            <el-descriptions-item v-if="selectedEdge.manual && selectedEdge.transportDesc" label="传输说明">
              {{ selectedEdge.transportDesc }}
            </el-descriptions-item>
            <el-descriptions-item v-if="selectedEdge.manual && selectedEdge.bandwidth" label="带宽">
              {{ selectedEdge.bandwidth }}
            </el-descriptions-item>
            <el-descriptions-item v-if="selectedEdge.manual && selectedEdge.remark" label="备注">
              {{ selectedEdge.remark }}
            </el-descriptions-item>
          </el-descriptions>
          <div class="action-col">
            <el-button size="small" type="warning" plain :loading="impactLoading" @click="simulateEdge(selectedEdge)">
              单点断链模拟
            </el-button>
            <el-button v-if="selectedEdge.manual && selectedEdge.manualId" size="small" type="danger" plain @click="deleteManualEdge(selectedEdge)">
              删除该手工链路
            </el-button>
          </div>
          <template v-if="impactResult">
            <div class="impact-box" :class="{ safe: impactResult.summary.affected_total === 0 }">
              <div class="impact-title">
                <el-tag size="small" type="danger">单点断链模拟</el-tag>
                <el-button link size="small" type="info" @click="clearImpact">清除</el-button>
              </div>
              <div class="impact-msg">{{ impactResult.summary.message }}</div>
              <div v-if="impactResult.affected_nodes?.length" class="impact-list">
                <div v-for="n in impactResult.affected_nodes" :key="n.id" class="impact-node" @click="selectNodeById(n.id)">
                  <span class="in-name ellipsis">{{ n.label }}</span>
                  <span class="mono muted">{{ n.ip }}</span>
                </div>
              </div>
            </div>
          </template>
        </template>
        <template v-else>
          <div class="detail-title"><span class="detail-name">拓扑统计</span></div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="节点总数">{{ displayGraph.stats.nodes }}</el-descriptions-item>
            <el-descriptions-item label="已纳管">{{ displayGraph.stats.managedNodes }}</el-descriptions-item>
            <el-descriptions-item label="未纳管">{{ displayGraph.stats.unmanagedNodes }}</el-descriptions-item>
            <el-descriptions-item label="链路总数">{{ displayGraph.stats.edges }}</el-descriptions-item>
            <el-descriptions-item label="双向确认">{{ displayGraph.stats.mutualEdges }}</el-descriptions-item>
            <el-descriptions-item label="并行链路组">{{ displayGraph.stats.aggregatedPairs }}</el-descriptions-item>
          </el-descriptions>
          <div class="detail-sub">操作提示</div>
          <ul class="tips">
            <li>单击节点或链路查看详情，右键设备打开圆盘菜单可查看最新快照文本与解析信息</li>
            <li>拖拽节点调整布局，管理员可保存布局</li>
            <li>历史回溯或拓扑对比中，新增节点/链路以绿色高亮</li>
            <li>选中节点/链路可就地做单点宕机/断链模拟；完整影响排行见「网络分析 → 故障影响评估」</li>
            <li>新增手工/补充链路请切换到「端口拓扑」页签，此处可查看与删除</li>
          </ul>
        </template>
      </div>
    </div>
    <div v-else-if="!loading" class="card card-pad empty-guide">
      <el-empty description="当前网络暂无拓扑数据，请先解析该网络的快照" :image-size="78">
        <el-button v-if="network" type="primary" @click="$router.push({ path: '/snapshots', query: { network } })">前往快照管理</el-button>
      </el-empty>
    </div>

    <el-dialog v-model="helpVisible" title="设备拓扑操作帮助" width="620px">
      <div class="help-list">
        <div class="help-item"><b>分层布局</b>：横向/纵向按设备层级自动分层，点击「自动布局」可重新排布；拖拽节点可手动微调。</div>
        <div class="help-item"><b>连通类型</b>：连线默认在曲线与折线间自动混用，可按需切换为纯曲线（更易区分交叉）或纯折线（更整齐）。</div>
        <div class="help-item"><b>楼层分组</b>：勾选「按楼层分组」后接入设备按楼层归组展示，适合大型园区网络导览。</div>
        <div class="help-item"><b>查找定位</b>：搜索设备名称或 IP，回车自动定位并高亮目标设备。</div>
        <div class="help-item"><b>历史回溯</b>：右上选择历史解析批次，可查看该时刻拓扑并高亮新增/消失的节点与链路。</div>
        <div class="help-item"><b>故障模拟</b>：选中节点或链路可就地模拟单点宕机/断链，查看受影响设备清单。</div>
        <div class="help-item"><b>保存布局</b>：管理员调整后可保存，下次进入自动恢复；「重置布局」恢复自动排布。</div>
        <div class="help-item"><b>导出分享</b>：支持导出 PNG / SVG / GraphML，也可生成 Mermaid 源码或推送到企业微信。</div>
      </div>
      <template #footer>
        <el-button type="primary" @click="helpVisible = false">知道了</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="mermaidVisible" title="Mermaid 拓扑" width="860px" top="5vh">
      <div class="toolbar-row" style="margin-bottom: 10px">
        <el-radio-group v-model="mermaidTab" size="small">
          <el-radio-button value="preview">渲染预览</el-radio-button>
          <el-radio-button value="source">源码</el-radio-button>
        </el-radio-group>
        <el-tag v-if="mermaidSourceLabel" size="small" :type="mermaidSourceLabel === 'llm' ? 'success' : 'info'">
          {{ mermaidSourceLabel === 'llm' ? '大模型生成' : '本地生成' }}
        </el-tag>
        <div class="flex1"></div>
        <el-button size="small" @click="copyMermaid">复制源码</el-button>
        <el-button v-if="canManage" size="small" type="primary" plain @click="saveMermaidFile">保存到拓扑目录</el-button>
      </div>
      <div v-if="mermaidTab === 'preview'" class="mermaid-preview" v-loading="mermaidRendering">
        <div ref="mermaidEl"></div>
      </div>
      <el-input v-else v-model="mermaidContent" type="textarea" :rows="22" class="mono" />
    </el-dialog>

    <!-- 拓扑对比（原「拓扑图层」页的快照对比并入此处） -->
    <el-drawer v-model="compareDrawer.visible" title="拓扑对比" size="460px" :modal="false" :close-on-click-modal="false"
               @open="loadCompareRuns">
      <div class="muted" style="margin-bottom: 10px">
        任选两次解析批次，对比新增/消失的设备与链路；对比结果会在左侧拓扑中以绿色高亮新增节点与新增链路。
      </div>
      <div class="compare-form">
        <div class="compare-field">
          <span class="muted">基准批次</span>
          <el-select v-model="compareDrawer.fromRun" placeholder="选择基准批次" style="width: 100%">
            <el-option v-for="r in compareRuns" :key="r.id" :label="runLabel(r)" :value="r.id" />
          </el-select>
        </div>
        <div class="compare-field">
          <span class="muted">对比批次</span>
          <el-select v-model="compareDrawer.toRun" placeholder="选择对比批次" style="width: 100%">
            <el-option v-for="r in compareRuns" :key="r.id" :label="runLabel(r)" :value="r.id" />
          </el-select>
        </div>
        <div class="toolbar-row">
          <el-button type="primary" :loading="compareDrawer.loading"
                     :disabled="!compareDrawer.fromRun || !compareDrawer.toRun || compareDrawer.fromRun === compareDrawer.toRun"
                     @click="doCompare">开始对比</el-button>
          <el-button v-if="compareResult" @click="clearCompare">清除对比</el-button>
        </div>
      </div>
      <template v-if="compareResult">
        <div class="compare-stats">
          <div class="cs-card">
            <span>新增设备</span><b class="add">{{ compareResult.stats.nodes_added }}</b>
            <small>{{ compareResult.stats.from_nodes }} → {{ compareResult.stats.to_nodes }} 台</small>
          </div>
          <div class="cs-card">
            <span>消失设备</span><b class="del">{{ compareResult.stats.nodes_removed }}</b>
            <small>基准 {{ compareResult.stats.from_nodes }} 台</small>
          </div>
          <div class="cs-card">
            <span>新增链路</span><b class="add">{{ compareResult.stats.edges_added }}</b>
            <small>{{ compareResult.stats.from_edges }} → {{ compareResult.stats.to_edges }} 条</small>
          </div>
          <div class="cs-card">
            <span>消失链路</span><b class="del">{{ compareResult.stats.edges_removed }}</b>
            <small>基准 {{ compareResult.stats.from_edges }} 条</small>
          </div>
        </div>
        <div class="cmp-section">
          <div class="cmp-title add">新增节点（{{ compareResult.diff.nodes_added.length }}）</div>
          <div v-for="n in compareResult.diff.nodes_added" :key="'na' + n.label" class="diff-item add">
            {{ n.label }} <span class="muted mono">{{ n.ip }}</span>
          </div>
          <span v-if="!compareResult.diff.nodes_added.length" class="muted">无</span>
        </div>
        <div class="cmp-section">
          <div class="cmp-title del">消失节点（{{ compareResult.diff.nodes_removed.length }}）</div>
          <div v-for="n in compareResult.diff.nodes_removed" :key="'nr' + n.label" class="diff-item del">
            {{ n.label }} <span class="muted mono">{{ n.ip }}</span>
          </div>
          <span v-if="!compareResult.diff.nodes_removed.length" class="muted">无</span>
        </div>
        <div class="cmp-section">
          <div class="cmp-title add">新增链路（{{ compareResult.diff.edges_added.length }}）</div>
          <div v-for="(e, i) in compareResult.diff.edges_added" :key="'ea' + i" class="diff-item add">
            {{ e.src }} ⇄ {{ e.dst }} <span class="muted">×{{ e.count }}</span>
          </div>
          <span v-if="!compareResult.diff.edges_added.length" class="muted">无</span>
        </div>
        <div class="cmp-section">
          <div class="cmp-title del">消失链路（{{ compareResult.diff.edges_removed.length }}）</div>
          <div v-for="(e, i) in compareResult.diff.edges_removed" :key="'er' + i" class="diff-item del">
            {{ e.src }} ⇄ {{ e.dst }} <span class="muted">×{{ e.count }}</span>
          </div>
          <span v-if="!compareResult.diff.edges_removed.length" class="muted">无</span>
        </div>
      </template>
      <el-empty v-else description="选择两个不同解析批次后点击「开始对比」" :image-size="60" />
    </el-drawer>

    <DeviceSnapshotDialog
      v-model="snapDialog.visible"
      :network="network"
      :ip="snapDialog.ip"
      :label="snapDialog.label"
      :initial-tab="snapDialog.tab"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Download, ArrowDown, Promotion, FullScreen, QuestionFilled } from '@element-plus/icons-vue'
import DeviceTopologyX6 from '../components/DeviceTopologyX6.vue'
import DeviceSnapshotDialog from '../components/DeviceSnapshotDialog.vue'
import { get, post, put, del, qs, shortPort, ROLE_COLORS, ROLE_LABELS } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const route = useRoute()
const router = useRouter()
const networks = computed(() => appState.networks || [])
const canManage = computed(() => appState.auth.user?.role === 'admin')
const network = ref(appState.currentNetwork || '')
const graph = ref(null)
const loading = ref(false)
const layout = ref('LR')
const edgeStyle = ref('curve')
const search = ref('')
const fsRoot = ref(null)
const fsMode = ref(false)
const helpVisible = ref(false)
let usingNativeFs = false

function refitCanvas() {
  nextTick(() => setTimeout(() => { graphRef.value?.fit?.() }, 140))
}

function onFullscreenChange() {
  // 浏览器原生全屏被 Esc 或系统退出时，同步退出页面全屏模式
  if (!document.fullscreenElement && fsMode.value && usingNativeFs) {
    usingNativeFs = false
    fsMode.value = false
    refitCanvas()
  }
}

function enterFullscreen() {
  fsMode.value = true
  usingNativeFs = false
  document.addEventListener('fullscreenchange', onFullscreenChange)
  const el = fsRoot.value
  if (el?.requestFullscreen) {
    el.requestFullscreen().then(() => { usingNativeFs = true }).catch(() => { usingNativeFs = false })
  }
  refitCanvas()
}

function exitFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  usingNativeFs = false
  fsMode.value = false
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  refitCanvas()
}

function toggleFullscreen() {
  if (fsMode.value) exitFullscreen()
  else enterFullscreen()
}

function onGlobalKeydown(e) {
  // 全屏模式下 Esc 退出全屏（原生全屏已由 fullscreenchange 处理）
  if (e.key === 'Escape' && fsMode.value && !document.fullscreenElement) {
    exitFullscreen()
    e.preventDefault()
  }
}

function autoLayout() {
  graphRef.value?.runLayout?.(layout.value)
  ElMessage.success('已重新执行自动布局')
}

async function doSearch() {
  await nextTick()
  const text = String(search.value || '').trim()
  const res = graphRef.value?.searchNow?.()
  if (!text) return
  const count = Number(res?.count || 0)
  if (count > 0) ElMessage.success(`匹配 ${count} 台设备，已定位到：${res?.label || text}`)
  else ElMessage.warning(`未找到匹配「${text}」的设备`)
}
const showUnmanaged = ref(false)
const showEdgeLabels = ref(true)
const groupByFloor = ref(false)
const selectedNode = ref(null)
const selectedEdge = ref(null)
const graphRef = ref(null)
const rootSaving = ref(false)
const currentNetMeta = computed(() => (appState.networks || []).find((n) => n.network === network.value) || null)
const currentRoot = computed(() => {
  const r = graph.value?.root
  if (!r || (!r.ip && !r.label)) return null
  return r
})
const roleColors = ROLE_COLORS
const roleLabels = ROLE_LABELS

const savedPositions = ref({})
const savingLayout = ref(false)
const hasSavedLayout = computed(() => Object.keys(savedPositions.value || {}).length > 0)
const timelineRuns = ref([])
const selectedRun = ref('')
const historyView = ref(null)
const impactResult = ref(null)
const impactLoading = ref(false)

const compareDrawer = reactive({ visible: false, loading: false, fromRun: null, toRun: null })
const snapDialog = reactive({ visible: false, ip: '', label: '', tab: 'parsed' })
const compareRuns = ref([])
const compareResult = ref(null)
const mermaidVisible = ref(false)
const mermaidTab = ref('preview')
const mermaidContent = ref('')
const mermaidSourceLabel = ref('local')
const mermaidRendering = ref(false)
const mermaidEl = ref(null)

const displayGraph = computed(() => historyView.value?.graph || graph.value)
const layoutNodeMap = computed(() => {
  const m = {}
  for (const n of displayGraph.value?.nodes || []) m[n.id] = n
  return m
})
const nodeMap = computed(() => layoutNodeMap.value)

const topoHighlights = computed(() => {
  const nodes = []
  const links = []
  const diff = historyView.value?.diff
  if (diff) {
    for (const n of diff.nodes_added || []) nodes.push({ name: n.label, ip: n.ip, color: '#16a34a' })
    for (const e of diff.edges_added || []) links.push({ src: e.src, dst: e.dst, color: '#16a34a', bidirectional: true })
  }
  const cmp = compareResult.value
  if (cmp && !historyView.value) {
    for (const n of cmp.diff?.nodes_added || []) nodes.push({ name: n.label, ip: n.ip, color: '#16a34a' })
    for (const e of cmp.diff?.edges_added || []) links.push({ src: e.src, dst: e.dst, color: '#16a34a', bidirectional: true })
  }
  if (impactResult.value) {
    const t = impactResult.value.target || {}
    if (impactResult.value.type === 'node') {
      nodes.push({ id: t.id, name: t.label, ip: t.ip, color: '#f97316' })
      for (const n of impactResult.value.affected_nodes || []) nodes.push({ name: n.label, ip: n.ip, color: '#dc2626' })
    } else if (impactResult.value.type === 'edge') {
      links.push({ src: t.source_label, dst: t.target_label, color: '#dc2626', bidirectional: true })
      for (const n of impactResult.value.affected_nodes || []) nodes.push({ name: n.label, ip: n.ip, color: '#dc2626' })
    }
  }
  if (!nodes.length && !links.length) return null
  return { nodes, links }
})

const neighborEdges = computed(() => {
  if (!selectedNode.value || !displayGraph.value) return []
  const id = selectedNode.value.id
  return displayGraph.value.edges.filter((e) => e.source === id || e.target === id)
})

function fmtTime(t) {
  if (!t) return ''
  return String(t).slice(0, 16)
}
function otherId(e) {
  return e.source === selectedNode.value.id ? e.target : e.source
}
function minePort(e) {
  return e.source === selectedNode.value.id ? e.sourcePort : e.targetPort
}
function otherPort(e) {
  return e.source === selectedNode.value.id ? e.targetPort : e.sourcePort
}
function nodeName(id) {
  return nodeMap.value[id]?.label || id
}
function selectNodeById(id) {
  if (nodeMap.value[id]) {
    selectedNode.value = nodeMap.value[id]
    selectedEdge.value = null
    impactResult.value = null
  }
}
function onSelectNode(node) {
  selectedNode.value = node
  selectedEdge.value = null
  if (!node || !impactResult.value || impactResult.value.target?.id !== node.id) {
    impactResult.value = null
  }
}
function onSelectEdge(edge) {
  selectedEdge.value = edge
  impactResult.value = null
  if (edge) selectedNode.value = null
}

function openSnapshotDialog(device, tab = 'parsed') {
  const d = device || {}
  if (!d.ip) {
    ElMessage.warning('该设备没有 IP 地址，无法查看快照')
    return
  }
  snapDialog.ip = d.ip
  snapDialog.label = d.label || d.alias || d.ip || ''
  snapDialog.tab = tab === 'text' ? 'text' : 'parsed'
  snapDialog.visible = true
}

async function copyDeviceText(device) {
  const d = device || {}
  const text = [d.label, d.ip].filter(Boolean).join(' ')
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制设备信息')
  } catch {
    ElMessage.warning('复制失败，请手动复制')
  }
}

function onDeviceAction({ action, device }) {
  const d = device || {}
  if (action === 'snapshot') openSnapshotDialog(d, 'text')
  else if (action === 'info') openSnapshotDialog(d, 'parsed')
  else if (action === 'terminal') {
    if (d.ip) goTerminal(d.ip)
  } else if (action === 'ports') {
    if (d.managed && d.ip) goPorts(d.ip)
  } else if (action === 'diagnose') {
    if (d.ip) goDiagnose(d.ip)
  } else if (action === 'copy') {
    copyDeviceText(d)
  }
}
function goTerminal(ip) {
  router.push({ path: '/terminal', query: { q: ip, ...(network.value ? { network: network.value } : {}) } })
}
function goIpam(ip) {
  router.push({ path: '/ipam', query: { q: ip, ...(network.value ? { network: network.value } : {}) } })
}
function goPorts(ip) {
  router.push({ path: '/ports', query: { network: network.value, device: ip } })
}
function goDiagnose(ip) {
  router.push({ path: '/diagnose', query: { q: ip, ...(network.value ? { network: network.value } : {}) } })
}

let loadSeq = 0

async function loadGraph() {
  const curNetwork = network.value
  if (!curNetwork) return
  const seq = ++loadSeq
  loading.value = true
  selectedNode.value = null
  selectedEdge.value = null
  impactResult.value = null
  historyView.value = null
  compareResult.value = null
  selectedRun.value = ''
  try {
    const [g, ly, tl] = await Promise.all([
      get(`/api/topology/${encodeURIComponent(curNetwork)}`),
      get(`/api/topology/${encodeURIComponent(curNetwork)}/layout`).catch(() => ({ positions: {} })),
      get(`/api/topology/${encodeURIComponent(curNetwork)}/timeline`).catch(() => ({ runs: [] })),
    ])
    // 忽略过期请求，避免快速切换页面/网络时旧响应覆盖新拓扑导致空白
    if (seq !== loadSeq) return
    graph.value = g
    savedPositions.value = ly.positions || {}
    timelineRuns.value = tl.runs || []
  } catch (e) {
    if (seq !== loadSeq) return
    ElMessage.error(e.message)
    graph.value = null
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function loadAll() {
  await loadGraph()
}

function runLabel(r) {
  return `#${r.id} · ${fmtTime(r.started_at)} · ${r.success || 0}/${r.devices || 0} 台`
}

async function loadCompareRuns() {
  if (!network.value) return
  try {
    const res = await get(`/api/topology/${encodeURIComponent(network.value)}/snapshots${qs({ limit: 40 })}`)
    compareRuns.value = res.runs || []
    if (compareRuns.value.length >= 2) {
      compareDrawer.toRun = compareRuns.value[0].id
      compareDrawer.fromRun = compareRuns.value[1].id
    } else if (compareRuns.value.length === 1) {
      compareDrawer.toRun = compareRuns.value[0].id
      compareDrawer.fromRun = null
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openCompare() {
  compareDrawer.visible = true
}

async function doCompare() {
  if (!network.value || !compareDrawer.fromRun || !compareDrawer.toRun) return
  compareDrawer.loading = true
  try {
    compareResult.value = await get(`/api/topology/${encodeURIComponent(network.value)}/compare${qs({
      from_run: compareDrawer.fromRun, to_run: compareDrawer.toRun,
    })}`)
    historyView.value = null
    selectedRun.value = ''
    selectedNode.value = null
    selectedEdge.value = null
    impactResult.value = null
    compareDrawer.visible = false
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    compareDrawer.loading = false
  }
}

function clearCompare() {
  compareResult.value = null
}

async function refresh() {
  await loadGraph()
}
defineExpose({ refresh, loadAll })

async function saveLayout() {
  const pos = graphRef.value?.getPositions?.() || {}
  if (!Object.keys(pos).length) {
    ElMessage.warning('当前没有可保存的节点位置')
    return
  }
  savingLayout.value = true
  try {
    await put(`/api/topology/${encodeURIComponent(network.value)}/layout`, { positions: pos })
    savedPositions.value = pos
    ElMessage.success(`布局已保存（${Object.keys(pos).length} 个节点）`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingLayout.value = false
  }
}

async function deleteManualEdge(edge) {
  if (!edge?.manualId || !network.value) return
  const kind = edge.linkType === 'manual' || edge.kind === 'manual' ? '手工链路' : '补充链路'
  try {
    await ElMessageBox.confirm(
      `确定删除${kind}：${nodeName(edge.source)}(${edge.sourcePort || '-'}) ⇄ ${nodeName(edge.target)}(${edge.targetPort || '-'}) 吗？`,
      '删除链路',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await del(`/api/topology/${encodeURIComponent(network.value)}/manual-links/${edge.manualId}`)
    ElMessage.success('链路已删除')
    selectedEdge.value = null
    await loadGraph()
  } catch (e) {
    ElMessage.error(e.message || String(e))
  }
}

async function resetLayout() {
  try {
    await ElMessageBox.confirm('确定清除手工保存的布局，恢复自动布局？', '重置布局', { type: 'warning' })
  } catch {
    return
  }
  try {
    await del(`/api/topology/${encodeURIComponent(network.value)}/layout`)
    savedPositions.value = {}
    ElMessage.success('已重置为自动布局')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function onSelectRun(val) {
  impactResult.value = null
  selectedNode.value = null
  selectedEdge.value = null
  compareResult.value = null
  if (!val) {
    historyView.value = null
    return
  }
  loading.value = true
  try {
    historyView.value = await get(`/api/topology/${encodeURIComponent(network.value)}/timeline/${val}`)
  } catch (e) {
    ElMessage.error(e.message)
    selectedRun.value = ''
    historyView.value = null
  } finally {
    loading.value = false
  }
}

async function setRootDevice(ip) {
  const meta = currentNetMeta.value
  if (!meta?.id) {
    ElMessage.warning('未找到当前网络信息，请刷新页面后重试')
    return
  }
  rootSaving.value = true
  try {
    await put(`/api/networks/${meta.id}`, { root_ip: ip || '' })
    ElMessage.success(ip ? '已设为网络根设备' : '已取消网络根设备')
    await refreshOverview()
    await loadGraph()
    if (ip) {
      const hit = (graph.value?.nodes || []).find((n) => n.ip === ip)
      if (hit) selectedNode.value = hit
    }
  } catch (e) {
    ElMessage.error(e.message || String(e))
  } finally {
    rootSaving.value = false
  }
}

async function simulateNode(node) {
  if (!node) return
  impactLoading.value = true
  try {
    impactResult.value = await get(`/api/analysis/${encodeURIComponent(network.value)}/impact?node=${encodeURIComponent(node.id)}`)
    const s = impactResult.value.summary
    if (s.affected_total === 0) ElMessage.success('该节点失效不会导致其他节点与核心断开')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    impactLoading.value = false
  }
}

async function simulateEdge(edge) {
  if (!edge) return
  impactLoading.value = true
  try {
    impactResult.value = await get(`/api/analysis/${encodeURIComponent(network.value)}/impact?edge=${encodeURIComponent(edge.id)}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    impactLoading.value = false
  }
}

function clearImpact() {
  impactResult.value = null
}

async function onExportCommand(cmd) {
  const net = network.value
  const cy = graphRef.value?.getCy()
  if (cmd === 'png') {
    if (!cy) return
    try {
      const dataUrl = await graphRef.value.exportPngDataUrl(2)
      if (!dataUrl) { ElMessage.warning('PNG 导出失败：画布为空'); return }
      const res = await post(`/api/topology/${encodeURIComponent(net)}/export`, { format: 'png', data: dataUrl })
      ElMessage.success(`PNG 已导出：${res.name}`)
    } catch (e) {
      ElMessage.error(e.message)
    }
  } else if (cmd === 'svg') {
    if (!cy) return
    try {
      const svgStr = await graphRef.value.exportSvgString()
      if (!svgStr) { ElMessage.warning('SVG 导出失败：画布为空'); return }
      const b64 = btoa(unescape(encodeURIComponent(svgStr)))
      const res = await post(`/api/topology/${encodeURIComponent(net)}/export`, { format: 'svg', data: b64 })
      ElMessage.success(`SVG 已导出：${res.name}`)
    } catch (e) {
      ElMessage.error(e.message)
    }
  } else if (cmd === 'graphml') {
    const link = document.createElement('a')
    link.href = `/api/topology/${encodeURIComponent(net)}/graphml`
    link.download = `${net}.graphml`
    link.click()
  } else if (cmd === 'mermaid') {
    try {
      const res = await get(`/api/topology/${encodeURIComponent(net)}/mermaid`)
      mermaidContent.value = res.content
      mermaidSourceLabel.value = 'local'
      mermaidTab.value = 'preview'
      mermaidVisible.value = true
      await nextTick()
      await renderMermaid()
    } catch (e) {
      ElMessage.error(e.message)
    }
  } else if (cmd === 'llm') {
    loading.value = true
    try {
      const res = await post(`/api/topology/${encodeURIComponent(net)}/llm`, {})
      mermaidContent.value = res.content
      mermaidSourceLabel.value = res.source
      mermaidTab.value = 'preview'
      mermaidVisible.value = true
      ElMessage({ type: res.source === 'llm' ? 'success' : 'warning', message: res.message })
      await nextTick()
      await renderMermaid()
    } catch (e) {
      ElMessage.error(e.message)
    } finally {
      loading.value = false
    }
  }
}

async function renderMermaid() {
  const code = (mermaidContent.value || '').replace(/```mermaid/g, '').replace(/```/g, '').trim()
  if (!mermaidEl.value || !code) return
  mermaidRendering.value = true
  try {
    const mermaid = (await import('mermaid')).default
    mermaid.initialize({ startOnLoad: false, theme: 'default', securityLevel: 'loose', flowchart: { useMaxWidth: true } })
    const { svg } = await mermaid.render(`mmd_${Date.now()}`, code)
    mermaidEl.value.innerHTML = svg
  } catch (e) {
    mermaidEl.value.innerHTML = `<pre style="color:#b91c1c">Mermaid 渲染失败：${e.message}</pre>`
  } finally {
    mermaidRendering.value = false
  }
}

async function copyMermaid() {
  try {
    await navigator.clipboard.writeText(mermaidContent.value)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('复制失败，请手动选择源码复制')
  }
}

async function saveMermaidFile() {
  try {
    await post(`/api/topology/${encodeURIComponent(network.value)}/save-mermaid`, { content: mermaidContent.value })
    ElMessage.success('已保存到拓扑目录')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function onPushCommand(cmd) {
  const net = network.value
  if (cmd === 'wecom') {
    try {
      const res = await post('/api/settings/wecom/send-topo', { network: net })
      if (res.ok) ElMessage.success('已推送企业微信')
      else ElMessage.warning(res.message)
    } catch (e) {
      ElMessage.error(e.message)
    }
  } else if (cmd === 'remote') {
    try {
      const res = await post('/api/settings/remote/upload', { network: net })
      const results = res.results || []
      const ok = results.filter((r) => r.ok).length
      if (results.length && ok === results.length) ElMessage.success(`已上传 ${ok} 个文件`)
      else ElMessage.warning(results.map((r) => `${r.path.split(/[\\/]/).pop()}: ${r.message}`).join('；') || '无可上传文件')
    } catch (e) {
      ElMessage.error(e.message)
    }
  }
}

watch(mermaidTab, async (val) => {
  if (val === 'preview' && mermaidVisible.value) {
    await nextTick()
    await renderMermaid()
  }
})

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      loadGraph()
    }
  },
)

onMounted(async () => {
  if (!appState.networks.length) {
    try {
      await refreshOverview()
    } catch {
      /* ignore */
    }
  }
  const qNet = typeof route.query.network === 'string' ? route.query.network : ''
  if (qNet && networks.value.some((n) => n.network === qNet)) {
    setCurrentNetwork(qNet)
    network.value = qNet
  }
  if (!network.value || !networks.value.some((n) => n.network === network.value)) {
    network.value = networks.value[0]?.network || ''
  }
  await loadGraph()
  const focus = typeof route.query.focus === 'string' ? route.query.focus : ''
  if (focus) {
    const n = (graph.value?.nodes || []).find((x) => x.ip === focus || x.label === focus)
    if (n) selectedNode.value = n
  }
  window.addEventListener('keydown', onGlobalKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
})
</script>

<style scoped>
.topology-view {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
/* 全屏模式：固定覆盖整个视口并最大化拓扑画布（浏览器不支持原生全屏时同样可用） */
.topology-view.fs-mode {
  position: fixed;
  inset: 0;
  z-index: 2100;
  margin: 0;
  padding: 10px 14px;
  background: var(--el-bg-color-page, #f5f7fa);
  max-width: none;
}
.topology-view.fs-mode .topo-body {
  min-height: 0;
}
.topology-view.fs-mode .graph-wrap {
  height: 100%;
}
.compare-banner {
  background: #f0fdf4;
  border-color: #bbf7d0;
  color: #166534;
}
.compare-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 14px;
}
.compare-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
}
.compare-stats {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 8px;
  margin-bottom: 12px;
}
.cs-card {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px 10px;
  background: #fbfcfe;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.cs-card span {
  font-size: 12px;
  color: #6b7280;
}
.cs-card b {
  font-size: 20px;
  line-height: 1.2;
}
.cs-card b.add,
.cmp-title.add,
.diff-item.add {
  color: #15803d;
}
.cs-card b.del,
.cmp-title.del,
.diff-item.del {
  color: #b91c1c;
}
.cs-card small {
  font-size: 11px;
  color: #9ca3af;
}
.cmp-section {
  margin-bottom: 12px;
}
.cmp-title {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 4px;
}
.diff-item {
  font-size: 12.5px;
  line-height: 1.8;
  word-break: break-all;
}
.toolbar-card {
  margin-bottom: 6px;
  padding: 8px 10px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.topo-toolbar-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 14px;
  flex-wrap: wrap;
}
.topo-toolbar-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}
.topo-toolbar-actions {
  justify-content: flex-end;
}
.topo-toolbar-sub {
  padding-top: 8px;
  border-top: 1px dashed var(--np-border);
}
.topo-toolbar-label {
  font-size: 12px;
  color: var(--np-text-muted);
}
.toolbar-divider {
  width: 1px;
  height: 18px;
  background: var(--np-border);
  margin: 0 2px;
}
.root-tag {
  max-width: 440px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.timeline-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 12px;
  margin-bottom: 10px;
  background: #fffbeb;
  border-color: #fde68a;
  font-size: 12px;
  color: #92400e;
}
.tb-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.tb-diff {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.diff-chip {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 5px;
}
.diff-chip.add {
  background: #dcfce7;
  color: #15803d;
}
.diff-chip.del {
  background: #fee2e2;
  color: #b91c1c;
}
.topo-body {
  flex: 1;
  min-height: 420px;
  display: flex;
  gap: 8px;
  overflow: hidden;
}
.graph-wrap {
  flex: 1;
  min-width: 0;
  position: relative;
  padding: 2px;
  overflow: hidden;
}
.graph-wrap > :deep(.cy-container),
.graph-wrap > :deep(.dt-wrap) {
  height: 100%;
  border: none;
}
.graph-legend {
  position: absolute;
  left: 14px;
  bottom: 12px;
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  max-width: calc(100% - 28px);
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 12px;
  color: #374151;
}
.graph-legend .legend-tip {
  color: #9ca3af;
  font-size: 11px;
  border-left: 1px solid #e5e7eb;
  padding-left: 10px;
}
.empty-guide {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.legend-item i {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.legend-item .unmanaged-dot {
  background: #fff;
  border: 1px dashed #6b7280;
}
.detail-panel {
  width: 290px;
  flex-shrink: 0;
  padding: 12px;
  overflow: auto;
}
.detail-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.detail-name {
  font-size: 15px;
  font-weight: 600;
  word-break: break-all;
}
.detail-sub {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin: 14px 0 8px;
}
.action-col {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}
.action-col .el-button {
  margin-left: 0;
  width: 100%;
}
.impact-box {
  margin-top: 10px;
  border: 1px solid #fecaca;
  background: #fef2f2;
  border-radius: 9px;
  padding: 9px 10px;
}
.impact-box.safe {
  border-color: #bbf7d0;
  background: #f0fdf4;
}
.impact-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.impact-msg {
  font-size: 12px;
  color: #7f1d1d;
  line-height: 1.55;
}
.impact-box.safe .impact-msg {
  color: #166534;
}
.impact-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 4px;
  margin: 8px 0;
}
.impact-stats > div {
  text-align: center;
  background: rgba(255, 255, 255, 0.7);
  border-radius: 6px;
  padding: 4px 2px;
}
.impact-stats b {
  display: block;
  font-size: 15px;
  color: #b91c1c;
}
.impact-stats span {
  font-size: 9.5px;
  color: #6b7280;
}
.impact-list {
  max-height: 160px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.impact-node {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  padding: 3px 4px;
  border-radius: 5px;
  cursor: pointer;
}
.impact-node:hover {
  background: rgba(255, 255, 255, 0.8);
}
.in-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.in-name {
  flex: 1;
  min-width: 0;
  color: #374151;
}
.neighbor-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.neighbor-item {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 7px 9px;
  cursor: pointer;
  transition: background 0.15s;
}
.neighbor-item:hover {
  background: #f1f5f9;
}
.neighbor-name {
  font-size: 13px;
  font-weight: 500;
  color: #111827;
  margin-bottom: 2px;
  word-break: break-all;
}
.neighbor-port {
  font-size: 11px;
  color: #6b7280;
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.tips {
  margin: 0;
  padding-left: 18px;
  font-size: 12px;
  color: #6b7280;
  line-height: 1.9;
}
.mermaid-preview {
  max-height: 68vh;
  overflow: auto;
  background: #fbfcfe;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 12px;
  text-align: center;
}
html.dark .timeline-banner { background: #1e293b; border-color: #334155; color: #fbbf24; }
html.dark .impact-box { background: #1f1315; border-color: #7f1d1d; }
html.dark .in-name, html.dark .neighbor-name { color: #e5e7eb; }
.help-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
  line-height: 1.7;
  color: #334155;
}
.help-item b {
  display: inline-block;
  min-width: 84px;
  color: #0f172a;
}
html.dark .help-list { color: #cbd5e1; }
html.dark .help-item b { color: #e5e7eb; }
</style>
