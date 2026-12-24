<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">IP 地址管理</h2>
        <div class="page-subtitle">统一维护网段与 IP 台账，自动与快照观测对账并检出冲突；网络申请审批通过后自动写入/更新台账</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="reloadAll">刷新</el-button>
        <el-button v-if="isAdmin" :icon="Aim" :loading="reconciling" @click="doReconcile">与快照对账</el-button>
        <el-button :icon="Download" @click="exportCsv">导出 IP 台账</el-button>
        <el-button v-if="isAdmin" :icon="Upload" @click="openImport">导入 IP 台账</el-button>
        <el-button v-if="isAdmin" type="primary" :icon="Plus" @click="openSubnetDialog()">新增网段</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 14px">
      <div class="stat-card">
        <div class="stat-label">已配置网段</div>
        <div class="stat-value">{{ summary.subnet_count || 0 }}</div>
        <div class="stat-hint">可用 IP 总数 {{ summary.total_ips || 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">已分配 / 占用 IP</div>
        <div class="stat-value">{{ summary.allocated || 0 }}</div>
        <div class="stat-hint">
          按快照观测统计 · 网关 {{ summary.gateway || 0 }} · 保留 {{ summary.reserved || 0 }} · 未登记占用 {{ summary.observed || 0 }}<template v-if="summary.disabled"> · 已禁用 {{ summary.disabled }}</template><template v-if="summary.registered"> · 仅登记参考 {{ summary.registered }}</template><template v-if="summary.out_of_subnet"> · 网段外台账 {{ summary.out_of_subnet }}</template>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">IP 使用率</div>
        <div class="stat-value">{{ summary.utilization || 0 }}%</div>
        <el-progress :percentage="Math.min(summary.utilization || 0, 100)" :show-text="false" :stroke-width="6" style="margin-top: 8px" />
      </div>
      <div class="stat-card clickable" @click="tab = 'conflicts'; loadConflicts()">
        <div class="stat-label">冲突 / 异常</div>
        <div class="stat-value" :class="{ danger: (summary.conflicts || 0) > 0 }">{{ summary.conflicts || 0 }}</div>
        <div class="stat-hint">错误 {{ summary.error_count || 0 }} · 提示 {{ summary.warning_count || 0 }} · 未登记 {{ summary.unregistered || 0 }}</div>
      </div>
    </div>

    <el-tabs v-model="tab" class="card card-pad" @tab-change="onTabChange">
      <!-- 台账 -->
      <el-tab-pane label="网段与 IP 台账" name="ledger">
        <div v-if="subnets.length" class="subnet-grid">
          <div v-for="s in subnets" :key="s.id" class="subnet-card" :class="{ active: subnetId === s.id, disabled: !s.enabled }"
               @click="viewSubnet(s)">
            <div class="subnet-head">
              <div class="subnet-title">
                <span class="subnet-name">{{ s.name || s.cidr }}</span>
                <el-tag size="small" type="info">{{ s.network_name }}</el-tag>
                <el-tag v-if="!s.enabled" size="small" type="warning">已停用</el-tag>
                <el-tag v-if="s.conflicts" size="small" type="danger">异常 {{ s.conflicts }}</el-tag>
              </div>
              <div v-if="isAdmin" class="subnet-actions" @click.stop>
                <el-button link size="small" type="primary" @click="openSubnetDialog(s)">编辑</el-button>
                <el-button link size="small" type="danger" @click="removeSubnet(s)">删除</el-button>
              </div>
            </div>
            <div class="subnet-cidr mono">{{ s.cidr }}</div>
            <div class="subnet-meta">
              <span v-if="s.vlan">VLAN {{ s.vlan }}</span>
              <span v-if="s.gateway">网关 {{ s.gateway }}</span>
              <span>{{ s.usable_total }} 个可用地址</span>
            </div>
            <el-progress :percentage="Math.min(s.utilization, 100)" :stroke-width="7" :show-text="false" />
            <div class="subnet-counts">
              <span><b>{{ s.allocated }}</b> 已分配</span>
              <span><b>{{ s.observed }}</b> 未登记</span>
              <span v-if="s.disabled"><b>{{ s.disabled }}</b> 已禁用</span>
              <span v-if="s.registered"><b>{{ s.registered }}</b> 仅登记</span>
              <span><b>{{ s.gateway ?? 0 }}</b> 网关</span>
              <span><b>{{ s.reserved }}</b> 保留</span>
              <span><b>{{ s.free }}</b> 空闲</span>
            </div>
          </div>
        </div>
        <div v-else class="empty-guide">
          <el-empty description="尚未配置网段" :image-size="70">
            <template v-if="isAdmin">
              <div class="muted" style="margin-bottom: 10px">配置网段后即可分配 IP、接收网络申请自动分配，并与快照观测自动对账</div>
              <el-button type="primary" :icon="Plus" @click="openSubnetDialog()">新增网段</el-button>
            </template>
            <div v-else class="muted">请联系管理员配置网段</div>
          </el-empty>
        </div>

        <template v-if="subnets.length">
          <div class="toolbar-row ledger-toolbar">
            <el-select v-model="filter.network" placeholder="全部网络" clearable style="width: 140px" @change="onNetworkFilter">
              <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
            </el-select>
            <el-select v-model="filter.subnetId" placeholder="全部 IP 网段" clearable style="width: 220px" @change="onFilterChange">
              <el-option v-for="s in filteredSubnetOptions" :key="s.id" :label="`${s.name || s.cidr}（${s.cidr}）`" :value="s.id" />
            </el-select>
            <recent-search-input v-model="keyword" history-key="ipam.highlight" placeholder="高亮查找 IP / MAC / 主机名 / 使用人" clearable style="flex: 1; min-width: 220px">
              <template #prefix><el-icon><Search /></el-icon></template>
            </recent-search-input>
            <el-button size="small" :icon="Timer" plain @click="openExpiring">临期地址</el-button>
            <span v-if="keyword.trim()" class="muted">匹配 {{ matchedTileCount }} 个 IP</span>
          </div>

          <div class="legend-row">
            <span class="legend-item"><i class="sq state-free"></i>空闲</span>
            <span class="legend-item"><i class="sq state-allocated"></i>已分配 / 快照观测在用</span>
            <span class="legend-item"><i class="sq state-observed"></i>已观测未登记（占用）</span>
            <span class="legend-item"><i class="sq state-disabled"></i>已禁用（绑定 1111-1111-1111）</span>
            <span class="legend-item"><i class="sq state-registered"></i>仅登记（参考，未观测）</span>
            <span class="legend-item"><i class="sq state-gateway"></i>网关（自动保留）</span>
            <span class="legend-item"><i class="sq state-reserved"></i>保留地址</span>
            <span class="legend-item"><i class="sq state-conflict"></i>冲突 / 异常</span>
            <span class="muted legend-tip">共 {{ gridTotals.groups || 0 }} 个 C 段 / {{ gridTotals.ips || 0 }} 个受管 IP；是否占用以设备快照观测为准，导入台账仅作参考登记；点击选中、<b>右键方块打开圆形快捷菜单（终端追踪等）</b></span>
          </div>

          <!-- 选中方块信息条 -->
          <div v-if="selectedTile" class="tile-info">
            <div class="tile-info-left">
              <div class="tile-info-head">
                <span class="mono tile-ip">{{ selectedTile.ip_address }}</span>
                <el-tag size="small" :type="tileTagType(selectedTile.tile_state)">{{ tileStateLabel(selectedTile.tile_state) }}</el-tag>
                <el-tag v-if="selectedTile.status === 'registered'" size="small" type="info" effect="plain">参考登记</el-tag>
                <span v-if="selectedTile.status === 'disabled'" class="muted">网络侧已绑定禁用占位 MAC 1111-1111-1111</span>
                <span v-if="selectedTile.is_gateway" class="muted">网关地址</span>
                <span class="muted">{{ selectedTile.network_name }} · {{ selectedTile.subnet_name || selectedTile.subnet_cidr }}</span>
              </div>
              <div class="tile-info-detail">
                <span v-if="selectedTile.owner || selectedTile.org">使用人：{{ [selectedTile.owner, selectedTile.org].filter(Boolean).join(' / ') }}</span>
                <span v-if="selectedTile.vlan_cidr" class="muted">
                  所属子网 {{ selectedTile.vlan_cidr }} · {{ selectedTile.vlan_interface || '-' }}<template v-if="selectedTile.vlan_id">（VLAN {{ selectedTile.vlan_id }}）</template> · VRF {{ selectedTile.vlan_vrf || '默认' }} · 网关 {{ selectedTile.vlan_gateway }}
                </span>
                <span v-else-if="selectedTile.subnet_cidr" class="muted">所属网段 {{ selectedTile.subnet_cidr }}<template v-if="selectedTile.subnet_gateway"> · 网关 {{ selectedTile.subnet_gateway }}</template></span>
                <span v-if="selectedTile.mac_display" class="mono">MAC {{ selectedTile.mac_display }}</span>
                <span v-if="selectedTile.hostname">主机名 {{ selectedTile.hostname }}</span>
                <span v-if="selectedTile.purpose">用途 {{ selectedTile.purpose }}</span>
                <span v-if="selectedTile.source_label">来源 {{ selectedTile.source_label }}<template v-if="selectedTile.request_id"> #{{ selectedTile.request_id }}</template></span>
                <span v-if="selectedTile.observed_mac_display || selectedTile.observed_hostname" class="muted">快照观测：{{ [selectedTile.observed_macs?.length ? selectedTile.observed_macs.join(' / ') : selectedTile.observed_mac_display, selectedTile.observed_hostname].filter(Boolean).join(' / ') }}</span>
                <span v-if="selectedTile.expires_at" :class="selectedTile.expired ? 'expiry-expired' : selectedTile.expiring ? 'expiry-soon' : 'muted'">
                  到期时间 {{ selectedTile.expires_at }}
                  <template v-if="selectedTile.expired">（已过期，建议回收）</template>
                  <template v-else-if="selectedTile.expires_in_days !== null">（剩余 {{ selectedTile.expires_in_days }} 天）</template>
                </span>
                <span v-if="selectedTile.note" class="muted">备注 {{ selectedTile.note }}</span>
              </div>
              <div v-if="selectedTile.conflict_messages?.length" class="tile-conflict">{{ selectedTile.conflict_messages.join('；') }}</div>
            </div>
            <div class="toolbar-row tile-info-actions">
              <template v-if="isAdmin">
                <el-button v-if="(selectedTile.ledger_status || selectedTile.status) === 'free'" size="small" type="primary" @click="openAllocate(selectedTile)">分配</el-button>
                <el-button v-if="(selectedTile.ledger_status || selectedTile.status) === 'free'" size="small" @click="openReserve(selectedTile)">保留</el-button>
                <el-button v-if="(selectedTile.ledger_status || selectedTile.status) === 'observed'" size="small" type="primary" @click="openAllocate(selectedTile)">登记归属</el-button>
                <el-button v-if="selectedTile.id && ['allocated', 'registered'].includes(selectedTile.ledger_status || selectedTile.status)" size="small" @click="openEdit(selectedTile)">编辑</el-button>
                <el-button v-if="selectedTile.id && (selectedTile.ledger_status || selectedTile.status) === 'reserved' && selectedTile.source !== 'auto'" size="small" @click="openEdit(selectedTile)">编辑</el-button>
                <el-button v-if="selectedTile.id && !['free', 'observed'].includes(selectedTile.ledger_status || selectedTile.status) && selectedTile.source !== 'auto'" size="small" type="danger" plain @click="releaseIp(selectedTile)">
                  {{ (selectedTile.ledger_status || selectedTile.status) === 'registered' ? '删除登记' : '释放' }}
                </el-button>
              </template>
              <el-button v-if="selectedTile.id" size="small" @click="openDetail(selectedTile.id)">详情</el-button>
              <el-button size="small" @click="copyIp(selectedTile.ip_address)">复制 IP</el-button>
            </div>
          </div>

          <div v-if="gridLoading" class="grid-loading muted" v-loading="true">加载 C 段数据…</div>
          <div v-else-if="displayGroups.length" class="cseg-list">
            <div v-for="g in displayGroups" :key="g.network_name + '|' + g.c_segment" class="card cseg-card">
              <div class="cseg-head">
                <div class="cseg-title">
                  <span class="mono cseg-ip">{{ g.c_segment }}</span>
                  <el-tag size="small" type="info">{{ g.network_name }}</el-tag>
                  <el-tag v-for="s in g.subnets" :key="s.id" size="small" effect="plain">{{ s.name || s.cidr }}</el-tag>
                </div>
                <div class="cseg-counts">
                  <span class="cc"><i class="sq state-allocated"></i>{{ g.counts.allocated }}</span>
                  <span class="cc"><i class="sq state-observed"></i>{{ g.counts.observed }}</span>
                  <span v-if="g.counts.disabled" class="cc"><i class="sq state-disabled"></i>{{ g.counts.disabled }}</span>
                  <span v-if="g.counts.registered" class="cc"><i class="sq state-registered"></i>{{ g.counts.registered }}</span>
                  <span v-if="g.counts.gateway" class="cc"><i class="sq state-gateway"></i>{{ g.counts.gateway }}</span>
                  <span class="cc"><i class="sq state-reserved"></i>{{ g.counts.reserved }}</span>
                  <span class="cc"><i class="sq state-free"></i>{{ g.counts.free }}</span>
                  <span v-if="g.counts.conflict" class="cc"><i class="sq state-conflict"></i>{{ g.counts.conflict }}</span>
                </div>
              </div>
              <div class="tile-grid" :ref="(el) => registerTileGrid(g, el)">
                <div v-if="subnetBoxes[g.network_name + '|' + g.c_segment]"
                     class="subnet-box"
                     :style="subnetBoxes[g.network_name + '|' + g.c_segment].style">
                  <span class="subnet-box-label">{{ subnetBoxes[g.network_name + '|' + g.c_segment].label }}</span>
                </div>
                <div v-for="ip in g.ips" :key="ip.network_name + ip.ip_address"
                     class="ip-tile"
                     :data-ip="ip.ip_address"
                     :class="['state-' + ip.tile_state, {
                       selected: isSelected(ip),
                       'is-gateway': ip.is_gateway,
                       'is-expiring': ip.expiring || ip.expired,
                       match: keyword.trim() && isMatch(ip),
                       dim: keyword.trim() && !isMatch(ip),
                     }]"
                     :title="tileTooltip(ip)"
                     @click="selectTile(ip)"
                     @contextmenu.prevent="openTileMenu($event, ip)">
                  <span>{{ ip.octet }}</span>
                </div>
              </div>
            </div>
          </div>
          <el-empty v-else description="当前筛选条件下没有受管 IP 地址" :image-size="64" />
        </template>
      </el-tab-pane>

      <!-- 冲突与未登记 -->
      <el-tab-pane name="conflicts">
        <template #label>
          冲突与异常
          <span v-if="conflictAlertCount" class="tab-count warn">{{ conflictAlertCount }}</span>
        </template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <el-radio-group v-model="conflictFilter" size="small" @change="conflictPage = 1">
            <el-radio-button value="">全部</el-radio-button>
            <el-radio-button value="error">冲突（错误）</el-radio-button>
            <el-radio-button value="warning">异常（提示）</el-radio-button>
            <el-radio-button value="unregistered">未登记占用</el-radio-button>
          </el-radio-group>
          <span class="muted">对账基于已解析快照中的 ARP / 设备资产 / LLDP 数据；在「系统设置」或「快照管理」重新解析后会自动更新</span>
        </div>
        <div class="muted" style="margin-bottom: 10px">
          MAC 与快照不一致时，可选择「采纳快照 MAC」覆盖登记值，或「保留登记 MAC」忽略本次观测差异（快照观测值变化后会重新提示）。
          绑定到 1111-1111-1111 的 IP 视为网络侧禁用，不再提示未登记占用；多个 IP 共用同一 MAC（如同一 VLAN 接口下的多个子网网关）
          属于正常情况，不单独告警；同一 IP 在快照中绑定多个 MAC 时按冲突告警。
        </div>
        <el-table v-if="filteredConflicts.length" :data="pagedConflicts" size="small" v-loading="conflictLoading">
          <el-table-column label="级别" width="76">
            <template #default="{ row }">
              <el-tag size="small" :type="row.severity === 'error' ? 'danger' : 'warning'">{{ row.severity === 'error' ? '错误' : '提示' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="label" label="类型" width="132" />
          <el-table-column prop="network_name" label="网络" width="96" />
          <el-table-column label="IP 地址" width="136">
            <template #default="{ row }"><span class="mono">{{ row.ip_address }}</span></template>
          </el-table-column>
          <el-table-column prop="message" label="说明" min-width="260" show-overflow-tooltip />
          <el-table-column label="操作" width="280" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.row_id" link size="small" @click="openDetail(row.row_id)">详情</el-button>
              <template v-if="isAdmin">
                <template v-if="row.type === 'mac_mismatch'">
                  <template v-if="conflictConfirm && conflictConfirm.key === `${row.row_id}:adopt_snapshot_mac`">
                    <span style="font-size: 12px; color: #b45309; margin-right: 4px">采纳快照 MAC {{ fmtMac(row.observed_mac) }}？</span>
                    <el-button link size="small" type="primary" @click="doResolveConflict">确认采纳</el-button>
                    <el-button link size="small" @click="cancelResolveConflict">取消</el-button>
                  </template>
                  <template v-else-if="conflictConfirm && conflictConfirm.key === `${row.row_id}:keep_ledger_mac`">
                    <span style="font-size: 12px; color: #b45309; margin-right: 4px">保留登记 MAC {{ fmtMac(row.mac_address) }}？</span>
                    <el-button link size="small" type="primary" @click="doResolveConflict">确认保留</el-button>
                    <el-button link size="small" @click="cancelResolveConflict">取消</el-button>
                  </template>
                  <template v-else>
                    <el-button link size="small" type="primary" @click="askResolveConflict(row, 'adopt_snapshot_mac')">采纳快照 MAC</el-button>
                    <el-button link size="small" @click="askResolveConflict(row, 'keep_ledger_mac')">保留登记 MAC</el-button>
                  </template>
                </template>
                <el-button v-else-if="row.type === 'unregistered' || row.type === 'observed_on_free'" link size="small" type="primary"
                           @click="openAllocateByConflict(row)">登记归属</el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!conflictLoading" description="暂无冲突或异常，台账与快照观测一致" :image-size="64" />
        <div v-if="filteredConflicts.length > conflictPageSize" class="pager-row">
          <span class="muted">共 {{ filteredConflicts.length }} 条</span>
          <el-pagination v-model:current-page="conflictPage" :page-size="conflictPageSize" :total="filteredConflicts.length"
                         layout="prev, pager, next" small background />
        </div>
      </el-tab-pane>

      <!-- IP-使用者对应关系 -->
      <el-tab-pane name="users">
        <template #label>
          IP-使用者对应
          <span v-if="mappingTotal" class="tab-count">{{ mappingTotal }}</span>
        </template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <el-select v-model="mappingFilter.network" placeholder="全部网络" clearable style="width: 140px" @change="loadMappings(1)">
            <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
          </el-select>
          <recent-search-input v-model="mappingFilter.q" history-key="ipam.mapping" placeholder="搜索 IP / MAC / 使用人 / 单位" clearable style="flex: 1; min-width: 220px"
                    @keyup.enter="loadMappings(1)" @clear="loadMappings(1)" @select="loadMappings(1)">
            <template #prefix><el-icon><Search /></el-icon></template>
          </recent-search-input>
          <el-button @click="loadMappings(1)">查询</el-button>
          <div class="flex1"></div>
          <el-button v-if="isAdmin" size="small" plain :disabled="!mappingTotal" @click="selectAllMatchingMappings">
            全选全部匹配 ({{ mappingTotal }})
          </el-button>
          <el-button v-if="isAdmin" size="small" plain :disabled="!mappingSelectedCount" @click="openBatchMappingOrg">
            批量修改所属单位 ({{ mappingSelectedCount }})
          </el-button>
          <el-button v-if="isAdmin" size="small" type="danger" plain :disabled="!mappingSelectedCount" @click="batchRemoveMappings">
            批量删除
          </el-button>
          <el-button v-if="isAdmin" plain @click="syncMappingsFromLedger">从 IP 台账同步</el-button>
          <el-button plain @click="exportMappingsCsv">导出对应关系</el-button>
          <el-button v-if="isAdmin" :icon="Upload" @click="openMappingImport">导入对应关系</el-button>
          <el-button v-if="isAdmin" type="primary" :icon="Plus" @click="openMappingDialog()">新增对应</el-button>
        </div>
        <div class="muted" style="margin-bottom: 10px">
          导入 IP 与使用者的对应关系（IP、MAC、使用人姓名、使用人单位）后，在「终端追踪」中可直接按 IP、MAC、使用人姓名或单位定位终端接入位置并显示使用人信息。
          由「IP 台账导入 / 分配」产生的使用人信息会自动同步到本表；在此编辑、批量修改所属单位会同步更新 IP 台账。删除对应关系会同时清空 IP 台账中该 IP 的登记 MAC、主机名、使用人、单位、电话、用途等信息（不会释放 IP）。
        </div>
        <div v-if="allMatchingSelected" class="muted" style="margin-bottom: 8px; color: #2563eb">
          已全选当前筛选条件下的全部 {{ mappingTotal }} 条匹配记录（不受分页限制）
          <el-button link type="primary" size="small" @click="clearAllMatchingSelection">取消全选</el-button>
        </div>
        <el-table v-if="mappings.length" ref="mappingTableRef" :data="mappings" size="small" v-loading="mappingLoading"
                  @selection-change="onMappingSelectionChange">
          <el-table-column type="selection" width="42" />
          <el-table-column label="网络" width="110">
            <template #default="{ row }">{{ row.network_name || '全部网络' }}</template>
          </el-table-column>
          <el-table-column label="IP 地址" width="140">
            <template #default="{ row }"><span class="mono">{{ row.ip_address }}</span></template>
          </el-table-column>
          <el-table-column label="MAC" width="140">
            <template #default="{ row }"><span class="mono">{{ row.mac_display || '-' }}</span></template>
          </el-table-column>
          <el-table-column prop="owner" label="使用人" min-width="100" show-overflow-tooltip />
          <el-table-column prop="org" label="单位" min-width="140" show-overflow-tooltip />
          <el-table-column prop="phone" label="联系电话" width="120" show-overflow-tooltip />
          <el-table-column prop="note" label="备注" min-width="140" show-overflow-tooltip />
          <el-table-column label="来源" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.source === 'import' ? 'success' : 'info'" effect="plain">{{ row.source_label }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="170" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="traceMapping(row)">终端定位</el-button>
              <el-button v-if="isAdmin" link size="small" type="primary" @click="openMappingDialog(row)">编辑</el-button>
              <el-button v-if="isAdmin" link size="small" type="danger" @click="removeMapping(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!mappingLoading" description="暂无 IP-使用者对应关系，可点击「导入对应关系」批量导入 CSV" :image-size="64" />
        <div v-if="mappingTotal > mappingPageSize" class="pager-row">
          <span class="muted">共 {{ mappingTotal }} 条</span>
          <el-pagination v-model:current-page="mappingPage" :page-size="mappingPageSize" :total="mappingTotal"
                         layout="prev, pager, next" small background @current-change="onMappingPageChange" />
        </div>
      </el-tab-pane>

      <!-- 动态 ARP 绑定 -->
      <el-tab-pane name="arp-dynamic">
        <template #label>
          动态 ARP
          <span v-if="arpDynamic.items.length" class="tab-count warn">{{ arpDynamic.items.length }}</span>
        </template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">
            「IP-MAC 绑定生效设备」ARP 表中的动态表项（未配置静态绑定），可单个或批量在设备上绑定为静态 ARP；绑定成功后相关告警自动解除。
          </span>
          <div class="flex1"></div>
          <el-button size="small" :icon="Refresh" :loading="arpDyLoading" @click="loadArpDynamic">刷新</el-button>
          <el-button v-if="isAdmin" size="small" type="primary" :disabled="!arpDySelection.length" :loading="arpDyBinding"
                     @click="openBindDialog(arpDySelection)">
            批量绑定 ({{ arpDySelection.length }})
          </el-button>
        </div>
        <el-table v-if="arpDynamic.items.length" :data="arpDynamic.items" size="small" v-loading="arpDyLoading"
                  @selection-change="(rows) => (arpDySelection = rows)">
          <el-table-column type="selection" width="42" />
          <el-table-column label="网络 / 设备" min-width="190" show-overflow-tooltip>
            <template #default="{ row }">
              <el-tag size="small" type="info" style="margin-right: 4px">{{ row.network_name }}</el-tag>
              {{ row.device_name }}<span class="muted mono">（{{ row.device_ip }}）</span>
            </template>
          </el-table-column>
          <el-table-column label="IP 地址" width="130">
            <template #default="{ row }"><span class="mono">{{ row.ip_address }}</span></template>
          </el-table-column>
          <el-table-column label="MAC 地址" width="150">
            <template #default="{ row }"><span class="mono">{{ row.mac_display }}</span></template>
          </el-table-column>
          <el-table-column label="VLAN / 接口 / VPN" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">{{ [row.vlan ? 'VLAN ' + row.vlan : '', row.interface, row.vpn_instance].filter(Boolean).join(' · ') || '-' }}</template>
          </el-table-column>
          <el-table-column label="将执行的绑定命令" min-width="280" show-overflow-tooltip>
            <template #default="{ row }"><span class="mono">{{ row.command || '暂不支持该厂商' }}</span></template>
          </el-table-column>
          <el-table-column label="操作" width="90" fixed="right">
            <template #default="{ row }">
              <el-button v-if="isAdmin" link size="small" type="primary" :disabled="!row.command"
                         @click="openBindDialog([row])">绑定</el-button>
              <span v-else class="muted">只读</span>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!arpDyLoading"
                  :description="arpDynamic.devices.length ? '绑定生效设备当前没有动态 ARP 表项' : '尚未指定 IP-MAC 绑定生效设备，请先在「网络与设备」编辑设备并开启该开关'"
                  :image-size="64" />
      </el-tab-pane>
    </el-tabs>

    <!-- IP 方块右键圆形菜单 -->
    <div v-if="tileMenu.visible && tileMenu.row" class="tile-menu-mask" @click="closeTileMenu" @contextmenu.prevent="closeTileMenu">
      <div class="tile-menu-origin" :style="{ left: tileMenu.x + 'px', top: tileMenu.y + 'px' }">
        <div class="tile-menu-center" :title="`${tileMenu.row.ip_address}（点击关闭）`" @click.stop="closeTileMenu">
          <span class="mono">{{ tileMenu.row.ip_address.split('.').slice(-1)[0] }}</span>
          <small>IP</small>
        </div>
        <button v-for="(item, idx) in tileMenuItems" :key="item.key" type="button"
                class="tile-menu-item" :class="{ primary: item.primary, danger: item.danger }"
                :style="radialStyle(idx, tileMenuItems.length)" :title="item.label"
                @click.stop="runTileMenu(item)">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </button>
      </div>
    </div>

    <!-- 网段新增/编辑 -->
    <subnet-dialog v-model="subnetDialog.visible" :networks="networks" :row="subnetDialog.row"
                   :default-network="filter.network" @saved="reloadAll" />

    <!-- 分配 / 登记 -->
    <allocate-dialog v-model="allocDialog.visible" :networks="networks" :title="allocDialog.title"
                     :locked="allocDialog.locked" :initial="allocDialog.initial" @saved="reloadAll" />

    <!-- 保留 -->
    <reserve-dialog v-model="reserveDialog.visible" :initial="reserveDialog.initial" @saved="reloadAll" />

    <!-- 编辑台账 -->
    <edit-ip-dialog v-model="editDialog.visible" :row="editDialog.row" @saved="onIpEdited" @changed="reloadAll" />

    <!-- 导入 CSV -->
    <import-dialog v-model="importDialog.visible" :subnets="subnets" :default-subnet-id="importDialog.defaultSubnetId"
                   @saved="reloadAll" @switch-mapping="switchToMappingImport" />

    <!-- 导入 IP-使用者对应关系 -->
    <mapping-import-dialog v-model="mappingImportDialog.visible" :networks="networks"
                           :initial-network="mappingImportDialog.initialNetwork" :initial-csv="mappingImportDialog.initialCsv"
                           @saved="onMappingImported" />

    <!-- 编辑 IP-使用者对应 -->
    <mapping-dialog v-model="mappingDialog.visible" :networks="networks" :initial="mappingDialog.initial" @saved="reloadAll" />

    <!-- 批量修改对应关系所属单位 -->
    <mapping-batch-dialog v-model="mappingBatchDialog.visible" :count="mappingBatchDialog.count"
                          :payload="mappingBatchDialog.payload" @saved="reloadAll" />

    <!-- 动态 ARP 绑定确认 -->
    <el-dialog v-model="expiringDialog.visible" title="临期与过期 IP 地址" width="880px" top="7vh">
      <div class="toolbar-row" style="margin-bottom: 8px">
        <span class="muted">查看未来</span>
        <el-select v-model="expiringDialog.days" size="small" style="width: 110px" @change="loadExpiring">
          <el-option :label="'7 天'" :value="7" />
          <el-option :label="'30 天'" :value="30" />
          <el-option :label="'90 天'" :value="90" />
        </el-select>
        <span class="muted">内到期的分配/保留地址；过期后建议及时确认回收</span>
        <div class="flex1"></div>
        <el-tag v-if="expiringDialog.expired" size="small" type="danger" effect="plain">已过期 {{ expiringDialog.expired }}</el-tag>
        <el-tag v-if="expiringDialog.expiring" size="small" type="warning" effect="plain">临期 {{ expiringDialog.expiring }}</el-tag>
      </div>
      <el-table :data="expiringDialog.items" size="small" v-loading="expiringDialog.loading" empty-text="没有临期或过期的地址">
        <el-table-column label="网络" width="110" prop="network_name" />
        <el-table-column label="IP" width="130"><template #default="{ row }"><span class="mono">{{ row.ip_address }}</span></template></el-table-column>
        <el-table-column label="状态" width="100" prop="status_label" />
        <el-table-column label="使用人" width="110" prop="owner" show-overflow-tooltip />
        <el-table-column label="单位" min-width="130" prop="org" show-overflow-tooltip />
        <el-table-column label="到期时间" width="160" prop="expires_at" />
        <el-table-column label="建议" min-width="150">
          <template #default="{ row }">
            <el-tag size="small" :type="row.expired ? 'danger' : 'warning'" effect="plain">{{ row.suggestion }}</el-tag>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>

    <el-dialog v-model="arpBindDialog.visible" title="绑定动态 ARP 为静态绑定" width="680px">
      <div class="muted" style="margin-bottom: 8px">
        将在对应设备上执行以下配置命令（管理员操作，会写入设备配置；华为 CE 会自动 commit）。
      </div>
      <div v-for="g in arpBindGroups" :key="g.network_name + g.device_ip" class="arp-bind-group">
        <div class="arp-bind-head">
          <b>{{ g.device_name }}</b><span class="muted mono" style="margin-left: 6px">{{ g.device_ip }}</span>
          <el-tag size="small" type="info" style="margin-left: 6px">{{ g.network_name }}</el-tag>
        </div>
        <pre class="arp-bind-cmd">{{ g.commands.join('\n') }}</pre>
      </div>
      <div v-if="arpBindDialog.result" class="arp-bind-result" :class="{ bad: !arpBindDialog.result.ok }">
        <div>{{ arpBindDialog.result.message }}</div>
        <div v-for="r in (arpBindDialog.result.results || [])" :key="r.network_name + r.device_ip" class="muted" style="margin-top: 4px">
          {{ r.device_name }}（{{ r.device_ip }}）：{{ r.ok ? `已绑定 ${r.applied} 条` : r.error }}
        </div>
      </div>
      <template #footer>
        <el-button @click="arpBindDialog.visible = false">关闭</el-button>
        <el-button type="primary" :loading="arpDyBinding" @click="doBindDynamic">确认绑定</el-button>
      </template>
    </el-dialog>

    <!-- 详情抽屉 -->
    <ip-detail-drawer ref="detailRef" v-model="detailDrawer.visible" :ip-id="detailDrawer.id" />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, Download, Upload, Search, Aim, CopyDocument, View, Edit, Delete, Timer } from '@element-plus/icons-vue'
import { get, post, del, qs } from '../api'
import { appState, refreshOverview } from '../store'
import SubnetDialog from '../components/ipam/SubnetDialog.vue'
import AllocateDialog from '../components/ipam/AllocateDialog.vue'
import ReserveDialog from '../components/ipam/ReserveDialog.vue'
import EditIpDialog from '../components/ipam/EditIpDialog.vue'
import ImportDialog from '../components/ipam/ImportDialog.vue'
import MappingImportDialog from '../components/ipam/MappingImportDialog.vue'
import MappingDialog from '../components/ipam/MappingDialog.vue'
import MappingBatchDialog from '../components/ipam/MappingBatchDialog.vue'
import IpDetailDrawer from '../components/ipam/IpDetailDrawer.vue'

const route = useRoute()
const router = useRouter()
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const loading = ref(false)
const reconciling = ref(false)
const tab = ref('ledger')
const networks = ref([])
const subnets = ref([])
const summary = ref({})
const groups = ref([])
const gridTotals = ref({})
const gridLoading = ref(false)
const keyword = ref('')
const selectedTile = ref(null)
const filter = reactive({ network: '', subnetId: '' })
const arpDynamic = ref({ items: [], total: 0, devices: [] })
const arpDyLoading = ref(false)
const arpDySelection = ref([])
const arpDyBinding = ref(false)
const expiringDialog = reactive({ visible: false, loading: false, days: 30, items: [], expired: 0, expiring: 0 })

async function openExpiring() {
  expiringDialog.visible = true
  await loadExpiring()
}
async function loadExpiring() {
  expiringDialog.loading = true
  try {
    const res = await get(`/api/ipam/ips/expiring${qs({ days: expiringDialog.days, network: filter.network || '' })}`)
    expiringDialog.items = res.items || []
    expiringDialog.expired = res.expired || 0
    expiringDialog.expiring = res.expiring || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    expiringDialog.loading = false
  }
}

const arpBindDialog = reactive({ visible: false, rows: [], result: null })
const arpBindGroups = computed(() => {
  const map = new Map()
  for (const r of arpBindDialog.rows) {
    const key = `${r.network_name}|${r.device_ip}`
    if (!map.has(key)) map.set(key, { network_name: r.network_name, device_ip: r.device_ip, device_name: r.device_name, commands: [] })
    if (r.command) map.get(key).commands.push(r.command)
  }
  return [...map.values()]
})
const conflicts = ref([])
const conflictFilter = ref('')
const conflictLoading = ref(false)
const conflictPage = ref(1)
const conflictPageSize = 50

const subnetDialog = reactive({ visible: false, row: null })
const allocDialog = reactive({ visible: false, locked: false, title: '分配 IP', initial: {} })
const reserveDialog = reactive({ visible: false, initial: {} })
const editDialog = reactive({ visible: false, row: null })
const importDialog = reactive({ visible: false, defaultSubnetId: null })
const detailDrawer = reactive({ visible: false, id: null })
const detailRef = ref(null)
const mappings = ref([])
const mappingLoading = ref(false)
const mappingTotal = ref(0)
const mappingPage = ref(1)
const mappingPageSize = 20
const mappingFilter = reactive({ network: '', q: '' })
const mappingImportDialog = reactive({ visible: false, initialNetwork: '', initialCsv: '' })
const mappingDialog = reactive({ visible: false, initial: {} })
const mappingSelected = ref([])
const allMatchingSelected = ref(false)
const tileMenu = reactive({ visible: false, x: 0, y: 0, row: null })
const tileMenuItems = computed(() => {
  const row = tileMenu.row
  if (!row) return []
  const items = [
    { key: 'trace', label: '终端追踪', icon: Aim, primary: true, run: () => traceTileIp(row) },
    { key: 'copy', label: '复制 IP', icon: CopyDocument, run: () => copyIp(row.ip_address) },
  ]
  if (row.id) items.push({ key: 'detail', label: '详情', icon: View, run: () => openDetail(row.id) })
  if (isAdmin.value) {
    const st = row.ledger_status || row.status
    if (st === 'free') {
      items.push({ key: 'allocate', label: '分配', icon: Edit, run: () => openAllocate(row) })
    } else if (st === 'observed') {
      items.push({ key: 'register', label: '登记归属', icon: Edit, run: () => openAllocate(row) })
    } else if (['allocated', 'registered'].includes(st)
      || (st === 'reserved' && row.source !== 'auto')) {
      items.push({ key: 'edit', label: '编辑', icon: Edit, run: () => openEdit(row) })
    }
    if (row.id && st !== 'free' && st !== 'observed' && row.source !== 'auto') {
      items.push({
        key: 'release', label: st === 'registered' ? '删登记' : '释放', icon: Delete, danger: true,
        run: () => releaseIp(row),
      })
    }
  }
  return items
})
const mappingTableRef = ref(null)
let syncingMappingSelection = false
const mappingSelectedCount = computed(() => (allMatchingSelected.value ? mappingTotal.value : mappingSelected.value.length))
const mappingBatchDialog = reactive({ visible: false, count: 0, payload: {} })

const filteredSubnetOptions = computed(() => subnets.value.filter((s) => !filter.network || s.network_name === filter.network))
const filteredConflicts = computed(() => {
  if (!conflictFilter.value) return conflicts.value
  if (conflictFilter.value === 'unregistered') return conflicts.value.filter((c) => c.type === 'unregistered')
  return conflicts.value.filter((c) => c.severity === conflictFilter.value && c.type !== 'unregistered')
})
const conflictAlertCount = computed(() => conflicts.value.filter((c) => c.type !== 'unregistered').length)
const pagedConflicts = computed(() => {
  const start = (conflictPage.value - 1) * conflictPageSize
  return filteredConflicts.value.slice(start, start + conflictPageSize)
})

const TILE_STATE_LABELS = {
  free: '空闲', allocated: '已分配 / 快照观测在用', observed: '已观测未登记（占用）',
  disabled: '已禁用（绑定占位 MAC）', registered: '仅登记（参考，未观测）', reserved: '保留地址',
  gateway: '网关（自动保留）', conflict: '冲突 / 异常',
}
const TILE_STATE_TYPES = {
  free: 'info', allocated: 'success', observed: 'warning', disabled: 'info', registered: 'info',
  reserved: 'warning', gateway: 'primary', conflict: 'danger',
}

function tileStateLabel(s) {
  return TILE_STATE_LABELS[s] || s
}
function tileTagType(s) {
  return TILE_STATE_TYPES[s] || 'info'
}
const IPV4_EXACT_RE = /^\d{1,3}(?:\.\d{1,3}){3}$/
function isMatch(ip) {
  const k = keyword.value.trim().toLowerCase()
  if (!k) return true
  if (IPV4_EXACT_RE.test(k)) return String(ip.ip_address || '').toLowerCase() === k
  const vals = [ip.ip_address, ip.mac_display, ip.mac_address, ip.hostname, ip.owner, ip.org, ip.purpose,
    ip.note, ip.observed_mac_display, ip.observed_hostname, ip.observed_mac, ip.source_label, ip.subnet_name, ip.subnet_cidr]
  return vals.some((v) => String(v || '').toLowerCase().includes(k))
}
function isSelected(ip) {
  return !!selectedTile.value && selectedTile.value.network_name === ip.network_name && selectedTile.value.ip_address === ip.ip_address
}
function selectTile(ip) {
  selectedTile.value = ip
}
function openTileMenu(ev, ip) {
  ev.preventDefault()
  selectTile(ip)
  const pad = 170
  tileMenu.x = Math.min(Math.max(ev.clientX, pad), window.innerWidth - pad)
  tileMenu.y = Math.min(Math.max(ev.clientY, pad), window.innerHeight - pad)
  tileMenu.row = ip
  tileMenu.visible = true
}
function closeTileMenu() {
  tileMenu.visible = false
  tileMenu.row = null
}
function radialStyle(index, count) {
  const n = Math.max(count, 1)
  const angle = (-90 + (360 / n) * index) * Math.PI / 180
  const radius = n <= 2 ? 84 : (n === 3 ? 92 : (n === 4 ? 96 : 104))
  return {
    left: `${Math.cos(angle) * radius}px`,
    top: `${Math.sin(angle) * radius}px`,
  }
}
function runTileMenu(item) {
  const row = tileMenu.row
  closeTileMenu()
  if (item && row) item.run()
}
function traceTileIp(row) {
  router.push({
    path: '/terminal',
    query: { q: row.ip_address, ...(row.network_name ? { network: row.network_name } : {}) },
  })
}
function copyIp(text) {
  navigator.clipboard?.writeText(text).then(() => ElMessage.success('已复制 IP')).catch(() => {})
}
function tileTooltip(ip) {
  const lines = [
    `${ip.ip_address}（${tileStateLabel(ip.tile_state)}）`,
    `${ip.network_name} · ${ip.subnet_name || ip.subnet_cidr || '未归属网段'}`,
  ]
  if (ip.vlan_cidr) {
    lines.push(`所属子网：${ip.vlan_cidr}（${ip.vlan_interface || '-'}${ip.vlan_id ? ' / VLAN ' + ip.vlan_id : ''} · VRF ${ip.vlan_vrf || '默认'}）`)
    lines.push(`子网网关：${ip.vlan_gateway || '-'}`)
  } else if (ip.subnet_cidr) {
    lines.push(`所属网段：${ip.subnet_cidr}${ip.subnet_gateway ? '（网关 ' + ip.subnet_gateway + '）' : ''}`)
  }
  if (ip.is_gateway) lines.push('网关地址（自动保留）')
  if (ip.owner || ip.org) lines.push(`使用人：${[ip.owner, ip.org].filter(Boolean).join(' / ')}`)
  if (ip.mac_display) lines.push(`登记 MAC：${ip.mac_display}`)
  if (ip.hostname) lines.push(`主机名：${ip.hostname}`)
  if (ip.purpose) lines.push(`用途：${ip.purpose}`)
  if (ip.observed_macs?.length > 1) {
    lines.push(`快照观测 MAC：${ip.observed_macs.join(' / ')}`)
  } else if (ip.observed_mac_display || ip.observed_hostname) {
    lines.push(`快照观测：${[ip.observed_mac_display, ip.observed_hostname].filter(Boolean).join(' / ')}`)
  }
  if (ip.status === 'disabled') lines.push(`已禁用：绑定到占位 MAC ${ip.observed_macs?.[0] || ip.mac_display || '1111-1111-1111'}`)
  if (ip.conflict_messages?.length) lines.push(`异常：${ip.conflict_messages.join('；')}`)
  lines.push('点击查看详情或执行操作')
  return lines.join('\n')
}
const displayGroups = computed(() => {
  const k = keyword.value.trim()
  if (!k) return groups.value
  return groups.value.filter((g) => g.ips.some((ip) => isMatch(ip)))
})
const matchedTileCount = computed(() => {
  const k = keyword.value.trim()
  if (!k) return gridTotals.value.ips || 0
  let n = 0
  for (const g of groups.value) for (const ip of g.ips) if (isMatch(ip)) n += 1
  return n
})
// ---- 选中 IP 时用虚线框标出其所属子网范围 ----
const tileGridEls = new Map()
const subnetBoxes = ref({})
function registerTileGrid(g, el) {
  const key = `${g.network_name}|${g.c_segment}`
  if (el) tileGridEls.set(key, el)
  else tileGridEls.delete(key)
}
function ipToInt(ip) {
  const parts = String(ip || '').split('.')
  if (parts.length !== 4) return null
  const nums = parts.map((p) => Number(p))
  if (nums.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return null
  return ((nums[0] << 24) | (nums[1] << 16) | (nums[2] << 8) | nums[3]) >>> 0
}
function cidrRange(cidr) {
  const m = /^(\d{1,3}(?:\.\d{1,3}){3})\/(\d{1,2})$/.exec(String(cidr || '').trim())
  if (!m) return null
  const ipInt = ipToInt(m[1])
  const prefix = Number(m[2])
  if (ipInt === null || !Number.isInteger(prefix) || prefix < 0 || prefix > 32) return null
  const mask = prefix === 0 ? 0 : (0xFFFFFFFF << (32 - prefix)) >>> 0
  const start = (ipInt & mask) >>> 0
  const end = (start | (~mask >>> 0)) >>> 0
  return { start, end }
}
const selectedSubnet = computed(() => {
  const t = selectedTile.value
  if (!t) return null
  const cidr = t.vlan_cidr || t.subnet_cidr || ''
  const range = cidrRange(cidr)
  if (!range) return null
  const iface = t.vlan_interface || ''
  const vrf = t.vlan_vrf || ''
  const label = `${iface ? iface + ' ' : ''}${cidr}${vrf ? ' · ' + vrf : ''}`
  return { network: t.network_name, cidr, ...range, label }
})
async function updateSubnetBoxes() {
  await nextTick()
  const boxes = {}
  const sel = selectedSubnet.value
  if (!sel) {
    subnetBoxes.value = boxes
    return
  }
  for (const g of displayGroups.value) {
    if (g.network_name !== sel.network) continue
    const key = `${g.network_name}|${g.c_segment}`
    const gridEl = tileGridEls.get(key)
    if (!gridEl) continue
    const gridRect = gridEl.getBoundingClientRect()
    let minL = Infinity
    let minT = Infinity
    let maxR = -Infinity
    let maxB = -Infinity
    let hits = 0
    for (const ip of g.ips) {
      const v = ipToInt(ip.ip_address)
      if (v === null || v < sel.start || v > sel.end) continue
      const tileEl = gridEl.querySelector(`[data-ip="${ip.ip_address}"]`)
      if (!tileEl) continue
      const r = tileEl.getBoundingClientRect()
      minL = Math.min(minL, r.left)
      minT = Math.min(minT, r.top)
      maxR = Math.max(maxR, r.right)
      maxB = Math.max(maxB, r.bottom)
      hits += 1
    }
    if (!hits) continue
    boxes[key] = {
      label: sel.label,
      style: {
        left: `${minL - gridRect.left - 4}px`,
        top: `${minT - gridRect.top - 4}px`,
        width: `${maxR - minL + 8}px`,
        height: `${maxB - minT + 8}px`,
      },
    }
  }
  subnetBoxes.value = boxes
}
watch(
  () => (selectedTile.value
    ? `${selectedTile.value.network_name}|${selectedTile.value.ip_address}|${selectedTile.value.vlan_cidr || selectedTile.value.subnet_cidr || ''}`
    : ''),
  () => { updateSubnetBoxes() },
)
watch(displayGroups, () => { updateSubnetBoxes() }, { flush: 'post' })
function onWindowResize() {
  updateSubnetBoxes()
}
function onNetworkFilter() {
  if (filter.subnetId) {
    const sub = subnets.value.find((s) => s.id === filter.subnetId)
    if (sub && filter.network && sub.network_name !== filter.network) filter.subnetId = ''
  }
  onFilterChange()
}
function onFilterChange() {
  selectedTile.value = null
  loadGrid()
}
function onTabChange(name) {
  if (name === 'conflicts') loadConflicts()
  if (name === 'users') loadMappings(1)
  if (name === 'arp-dynamic') loadArpDynamic()
}
async function loadArpDynamic() {
  arpDyLoading.value = true
  try {
    arpDynamic.value = await get(`/api/ipam/arp-dynamic${qs({ network: filter.network || undefined })}`)
    arpDySelection.value = []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    arpDyLoading.value = false
  }
}
function openBindDialog(rows) {
  arpBindDialog.rows = rows.filter((r) => r.command)
  if (!arpBindDialog.rows.length) {
    ElMessage.warning('所选动态 ARP 项暂不支持自动生成绑定命令')
    return
  }
  arpBindDialog.result = null
  arpBindDialog.visible = true
}
async function doBindDynamic() {
  arpDyBinding.value = true
  arpBindDialog.result = null
  try {
    const res = await post('/api/ipam/arp-dynamic/bind', { ids: arpBindDialog.rows.map((r) => r.id) })
    arpBindDialog.result = res
    if (res.ok) ElMessage.success(res.message || '绑定成功')
    else ElMessage.warning(res.message || '绑定失败')
    await loadArpDynamic()
    loadSummary()
    refreshOverview().catch(() => {})
  } catch (e) {
    arpBindDialog.result = { ok: false, message: e.message, results: [] }
    ElMessage.error(e.message)
  } finally {
    arpDyBinding.value = false
  }
}
function viewSubnet(s) {
  filter.network = s.network_name
  filter.subnetId = s.id
  selectedTile.value = null
  tab.value = 'ledger'
  loadGrid()
}

async function loadSummary() {
  try {
    summary.value = await get('/api/ipam/summary')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function loadNetworks() {
  try {
    networks.value = (await get('/api/ipam/networks')).networks || []
  } catch {
    /* ignore */
  }
}
async function loadSubnets() {
  try {
    subnets.value = (await get('/api/ipam/subnets' + qs({ network: filter.network || undefined }))).subnets || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function findTile(network, ipAddress) {
  for (const g of groups.value) {
    for (const t of g.ips) {
      if (t.network_name === network && t.ip_address === ipAddress) return t
    }
  }
  return null
}
async function loadGrid() {
  gridLoading.value = true
  try {
    const res = await get(`/api/ipam/grid${qs({
      network: filter.network || undefined, subnet_id: filter.subnetId || undefined,
    })}`)
    groups.value = res.groups || []
    gridTotals.value = res.totals || {}
    if (selectedTile.value) {
      selectedTile.value = findTile(selectedTile.value.network_name, selectedTile.value.ip_address)
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    gridLoading.value = false
  }
}
async function loadConflicts() {
  conflictLoading.value = true
  conflictPage.value = 1
  conflictConfirm.value = null
  try {
    conflicts.value = (await get(`/api/ipam/conflicts${qs({ network: filter.network || undefined })}`)).items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    conflictLoading.value = false
  }
}
const conflictConfirm = ref(null)
function askResolveConflict(row, action) {
  conflictConfirm.value = { key: `${row.row_id}:${action}`, row, action }
}
function cancelResolveConflict() {
  conflictConfirm.value = null
}
async function doResolveConflict() {
  const cur = conflictConfirm.value
  if (!cur || !cur.row) return
  conflictConfirm.value = null
  try {
    const res = await post('/api/ipam/conflicts/resolve', { ip_id: cur.row.row_id, action: cur.action })
    ElMessage.success(res.message || '已处理')
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function fmtMac(mac) {
  const s = String(mac || '').replace(/[^0-9a-f]/gi, '').toLowerCase()
  if (s.length !== 12) return mac || '-'
  return `${s.slice(0, 4)}-${s.slice(4, 8)}-${s.slice(8, 12)}`
}
async function reloadAll() {
  loading.value = true
  try {
    await loadNetworks()
    await Promise.all([loadSummary(), loadSubnets(), loadGrid()])
    if (tab.value === 'conflicts') await loadConflicts()
    if (tab.value === 'users') await loadMappings()
    if (tab.value === 'arp-dynamic') await loadArpDynamic()
    refreshOverview().catch(() => {})
  } finally {
    loading.value = false
  }
}

async function doReconcile() {
  reconciling.value = true
  try {
    const res = await post('/api/ipam/reconcile', { network: filter.network || undefined })
    const r = res.result || {}
    ElMessage.success(`对账完成：观测 ${r.observed || 0}，新增 ${r.added || 0}，更新 ${r.updated || 0}，清理 ${r.cleared || 0}`)
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reconciling.value = false
  }
}

function openSubnetDialog(row) {
  subnetDialog.row = row || null
  subnetDialog.visible = true
}
async function removeSubnet(s) {
  try {
    await ElMessageBox.confirm(`确定删除网段「${s.name || s.cidr}（${s.cidr}）」吗？台账记录会保留为未归属网段。`, '删除确认', { type: 'warning' })
    await del(`/api/ipam/subnets/${s.id}`)
    ElMessage.success('已删除')
    if (filter.subnetId === s.id) filter.subnetId = ''
    await reloadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

function openAllocate(row) {
  const base = row || {}
  const st = row ? (row.ledger_status || row.status) : 'free'
  const isEmpty = !row || st === 'free'
  allocDialog.title = row && st === 'observed' ? `登记占用 ${row.ip_address}` : '分配 IP'
  allocDialog.locked = !!(row && st === 'observed')
  const obsMac = row?.observed_mac || ''
  const obsHost = row?.observed_hostname || ''
  allocDialog.initial = {
    network_name: base.network_name || filter.network || '',
    ip_address: base.ip_address || '',
    mac_address: isEmpty ? (base.mac_address || '') : (obsMac || base.mac_address || ''),
    hostname: isEmpty ? (base.hostname || '') : (obsHost || base.hostname || ''),
    owner: '', org: '', phone: '', purpose: '', note: '',
  }
  allocDialog.visible = true
}
function openAllocateByConflict(c) {
  allocDialog.title = `登记占用 ${c.ip_address}`
  allocDialog.locked = true
  allocDialog.initial = {
    network_name: c.network_name, ip_address: c.ip_address,
    mac_address: c.observed_mac || '', hostname: c.observed_hostname || '',
    owner: '', org: '', phone: '', purpose: '', note: '',
  }
  allocDialog.visible = true
}

function openReserve(row) {
  reserveDialog.initial = { network_name: row.network_name, ip_address: row.ip_address, owner: '', org: '', purpose: '', note: '' }
  reserveDialog.visible = true
}

function openEdit(row) {
  editDialog.row = row
  editDialog.visible = true
}
async function onIpEdited(id) {
  await reloadAll()
  await detailRef.value?.reloadIfShowing(id)
}
async function releaseIp(row) {
  try {
    const isRegistered = (row.ledger_status || row.status) === 'registered'
    await ElMessageBox.confirm(
      isRegistered
        ? `确定删除 IP ${row.ip_address} 的参考登记信息吗？删除后该 IP 的占用状态将以设备快照观测为准（不修改快照数据）。`
        : `确定释放 IP ${row.ip_address} 吗？释放后将清空使用人与绑定信息（历史记录保留）。`,
      isRegistered ? '删除登记确认' : '释放确认', { type: 'warning' },
    )
    await post(`/api/ipam/ips/${row.id}/release`, {})
    ElMessage.success(isRegistered ? '已删除登记' : '已释放')
    await reloadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

function openDetail(id) {
  detailDrawer.id = id
  detailDrawer.visible = true
}

function openImport() {
  importDialog.defaultSubnetId = filter.subnetId || subnets.value[0]?.id || null
  importDialog.visible = true
}

async function exportCsv() {
  try {
    const url = `/api/ipam/export${qs({
      network: filter.network || undefined, subnet_id: filter.subnetId || undefined,
      q: keyword.value.trim() || undefined,
    })}`
    const token = localStorage.getItem('netpivot.token') || ''
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } })
    if (!res.ok) throw new Error(`导出失败 (${res.status})`)
    const blob = await res.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `netpivot-ipam-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
    ElMessage.success('已导出 CSV')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// ================= IP-使用者对应关系 =================
async function loadMappings(page, keepSelection = false) {
  if (page) mappingPage.value = page
  mappingLoading.value = true
  try {
    const res = await get(`/api/ipam/user-mappings${qs({
      network: mappingFilter.network || undefined, q: mappingFilter.q.trim() || undefined,
      page: mappingPage.value, page_size: mappingPageSize,
    })}`)
    mappings.value = res.items || []
    mappingTotal.value = res.total || 0
    if (keepSelection && allMatchingSelected.value) {
      mappingSelected.value = mappings.value
      await nextTick()
      applyCurrentPageSelection(true)
    } else {
      mappingSelected.value = []
      allMatchingSelected.value = false
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    mappingLoading.value = false
  }
}
function onMappingPageChange() {
  loadMappings(undefined, true)
}
function applyCurrentPageSelection(selected) {
  const table = mappingTableRef.value
  if (!table) return
  syncingMappingSelection = true
  try {
    for (const row of mappings.value) table.toggleRowSelection(row, selected)
  } finally {
    nextTick(() => { syncingMappingSelection = false })
  }
}
function openMappingImport() {
  mappingImportDialog.initialNetwork = mappingFilter.network || ''
  mappingImportDialog.initialCsv = ''
  mappingImportDialog.visible = true
}
function switchToMappingImport(csv) {
  importDialog.visible = false
  tab.value = 'users'
  mappingFilter.network = filter.network || ''
  mappingImportDialog.initialNetwork = filter.network || ''
  mappingImportDialog.initialCsv = csv || ''
  mappingImportDialog.visible = true
  loadMappings(1)
}
async function onMappingImported() {
  mappingPage.value = 1
  await reloadAll()
}
function openMappingDialog(row) {
  mappingDialog.initial = row
    ? {
      id: row.id, network_name: row.network_name || '', ip_address: row.ip_address,
      mac_address: row.mac_display || '', owner: row.owner || '', org: row.org || '',
      phone: row.phone || '', note: row.note || '',
    }
    : { network_name: mappingFilter.network || '', ip_address: '', mac_address: '', owner: '', org: '', phone: '', note: '' }
  mappingDialog.visible = true
}
async function removeMapping(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除 ${row.ip_address} 的使用者对应关系（${row.owner || row.org || '-'}）吗？删除后将同时清空 IP 台账中该 IP 的登记 MAC、主机名、使用人、单位、电话等信息（不会释放 IP）。`,
      '删除确认', { type: 'warning' },
    )
    await del(`/api/ipam/user-mappings/${row.id}`)
    ElMessage.success('已删除')
    mappingPage.value = 1
    await reloadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}
async function syncMappingsFromLedger() {
  try {
    const res = await post('/api/ipam/user-mappings/sync-from-ledger', {
      network: mappingFilter.network || undefined,
    })
    ElMessage.success(`同步完成：新增 ${res.inserted ?? 0} 条，补全 ${res.updated ?? 0} 条`)
    mappingPage.value = 1
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function onMappingSelectionChange(rows) {
  if (syncingMappingSelection) return
  mappingSelected.value = rows
  if (allMatchingSelected.value) allMatchingSelected.value = false
}
function selectAllMatchingMappings() {
  if (!mappingTotal.value) {
    ElMessage.warning('当前筛选条件下没有可选择的对应关系')
    return
  }
  allMatchingSelected.value = true
  mappingSelected.value = mappings.value
  applyCurrentPageSelection(true)
  ElMessage.success(`已全选当前筛选条件下的全部 ${mappingTotal.value} 条匹配记录（当前页已勾选显示）`)
}
function clearAllMatchingSelection() {
  allMatchingSelected.value = false
  mappingSelected.value = []
  applyCurrentPageSelection(false)
}
function batchSelectionPayload() {
  if (allMatchingSelected.value) {
    return {
      all_filtered: true,
      network: mappingFilter.network || '',
      q: mappingFilter.q.trim() || '',
    }
  }
  return { ids: mappingSelected.value.map((m) => m.id) }
}
function openBatchMappingOrg() {
  if (!mappingSelectedCount.value) {
    ElMessage.warning('请先勾选需要修改的对应关系，或点击「全选全部匹配」')
    return
  }
  mappingBatchDialog.count = mappingSelectedCount.value
  mappingBatchDialog.payload = batchSelectionPayload()
  mappingBatchDialog.visible = true
}
async function batchRemoveMappings() {
  if (!mappingSelectedCount.value) {
    ElMessage.warning('请先勾选需要删除的对应关系，或点击「全选全部匹配」')
    return
  }
  try {
    await ElMessageBox.confirm(
      `确定删除选中的 ${mappingSelectedCount.value} 条对应关系吗？删除后将同时清空 IP 台账中对应 IP 的登记 MAC、主机名、使用人、单位、电话等信息（不会释放 IP）。`,
      '批量删除确认', { type: 'warning' },
    )
    const res = await post('/api/ipam/user-mappings/batch', {
      action: 'delete',
      ...batchSelectionPayload(),
    })
    ElMessage.success(`已删除 ${res.affected ?? 0} 条对应关系`)
    mappingPage.value = 1
    await reloadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}
function traceMapping(row) {
  router.push({
    path: '/terminal',
    query: { q: row.ip_address, ...(row.network_name ? { network: row.network_name } : {}) },
  })
}
async function exportMappingsCsv() {
  try {
    const url = `/api/ipam/user-mappings/export${qs({
      network: mappingFilter.network || undefined, q: mappingFilter.q.trim() || undefined,
    })}`
    const token = localStorage.getItem('netpivot.token') || ''
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } })
    if (!res.ok) throw new Error(`导出失败 (${res.status})`)
    const blob = await res.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `netpivot-ip-users-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
    ElMessage.success('已导出对应关系 CSV')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function applyRouteQuery() {
  const q = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  const net = typeof route.query.network === 'string' ? route.query.network.trim() : ''
  if (net) filter.network = net
  if (q) keyword.value = q
  if (route.query.tab === 'arp-dynamic') tab.value = 'arp-dynamic'
}
watch(() => route.query.tab, (v) => {
  if (v === 'arp-dynamic') {
    applyRouteQuery()
    tab.value = 'arp-dynamic'
    loadArpDynamic()
  }
})

watch(() => filter.network, () => {
  if (!filter.subnetId) {
    loadSubnets()
    loadGrid()
  }
})

watch(() => appState.currentNetwork, (val) => {
  if (val && filter.network !== val) {
    filter.network = val
    filter.subnetId = ''
    selectedTile.value = null
  }
})

onMounted(async () => {
  applyRouteQuery()
  window.addEventListener('resize', onWindowResize)
  await reloadAll()
  updateSubnetBoxes()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  tileGridEls.clear()
})
</script>

<style scoped>
.stat-value.danger {
  color: #dc2626;
}
.subnet-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.subnet-card {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 12px 14px;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
  background: #fff;
}
.subnet-card:hover {
  border-color: #93c5fd;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.07);
}
.subnet-card.active {
  border-color: #2563eb;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.12);
}
.subnet-card.disabled {
  opacity: 0.65;
}
.subnet-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}
.subnet-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}
.subnet-name {
  font-size: 14px;
  font-weight: 600;
  color: #111827;
}
.subnet-actions {
  flex-shrink: 0;
  white-space: nowrap;
}
.subnet-cidr {
  font-size: 13px;
  font-weight: 600;
  color: #1d4ed8;
  margin: 8px 0 4px;
}
.subnet-meta {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #6b7280;
  margin-bottom: 8px;
}
.subnet-counts {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #6b7280;
  margin-top: 8px;
}
.subnet-counts b {
  color: #111827;
  font-size: 13px;
}
.ledger-toolbar {
  margin-bottom: 10px;
}
.pager-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}
.tab-count {
  display: inline-block;
  margin-left: 4px;
  padding: 0 5px;
  border-radius: 8px;
  background: #eef2f7;
  color: #64748b;
  font-size: 11px;
  line-height: 16px;
}
.tab-count.warn {
  background: #fee2e2;
  color: #b91c1c;
}
.empty-guide {
  padding: 10px 0 4px;
}
.legend-row {
  display: flex;
  align-items: center;
  gap: 8px 14px;
  flex-wrap: wrap;
  margin-bottom: 10px;
  font-size: 12px;
  color: #4b5563;
}
.legend-item {
  display: inline-flex;
  align-items: center;
}
.legend-tip {
  margin-left: auto;
}
.sq {
  display: inline-block;
  width: 11px;
  height: 11px;
  border-radius: 3px;
  margin-right: 5px;
  vertical-align: -1px;
  border: 1px solid transparent;
}
.sq.state-free {
  background: #f1f5f9;
  border-color: #cbd5e1;
}
.sq.state-allocated {
  background: #22c55e;
  border-color: #16a34a;
}
.sq.state-observed {
  background: #f59e0b;
  border-color: #d97706;
}
.sq.state-disabled {
  background: #334155;
  border-color: #1e293b;
}
.sq.state-registered {
  background: #94a3b8;
  border-color: #64748b;
}
.sq.state-reserved {
  background: #8b5cf6;
  border-color: #7c3aed;
}
.sq.state-gateway {
  background: #0d9488;
  border-color: #0f766e;
}
.sq.state-conflict {
  background: #ef4444;
  border-color: #dc2626;
}

/* 选中 IP 信息条 */
.tile-info {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  background: #f8fafc;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 10px;
}
.tile-info-left {
  flex: 1;
  min-width: 240px;
}
.tile-info-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.tile-ip {
  font-size: 16px;
  font-weight: 700;
  color: #111827;
}
.tile-info-detail {
  display: flex;
  gap: 4px 14px;
  flex-wrap: wrap;
  font-size: 12.5px;
  color: #374151;
  margin-top: 6px;
}
.tile-conflict {
  color: #b91c1c;
  font-size: 12.5px;
  margin-top: 6px;
}
.tile-info-actions {
  flex-shrink: 0;
}

/* C 段方块分组 */
.cseg-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(440px, 1fr));
  gap: 12px;
}
.cseg-card {
  padding: 12px 14px;
}
.cseg-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.cseg-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.cseg-ip {
  font-size: 14px;
  font-weight: 700;
  color: #1d4ed8;
}
.cseg-counts {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  color: #6b7280;
}
.cc {
  display: inline-flex;
  align-items: center;
}
.cc .sq {
  margin-right: 3px;
}
.grid-loading {
  min-height: 110px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px dashed #dbe2ea;
  border-radius: 8px;
}
.tile-grid {
  position: relative;
  display: grid;
  grid-template-columns: repeat(16, minmax(0, 1fr));
  gap: 4px;
}
.subnet-box {
  position: absolute;
  z-index: 3;
  border: 2px dashed #2563eb;
  border-radius: 6px;
  background: rgba(37, 99, 235, 0.05);
  box-sizing: border-box;
  pointer-events: none;
  transition: all 0.15s ease;
}
.subnet-box-label {
  position: absolute;
  left: 2px;
  top: -16px;
  height: 15px;
  line-height: 15px;
  padding: 0 5px;
  border-radius: 3px;
  background: #2563eb;
  color: #fff;
  font-size: 10px;
  font-family: Consolas, monospace;
  white-space: nowrap;
}
.ip-tile {
  position: relative;
  aspect-ratio: 1 / 1;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: 600;
  cursor: pointer;
  user-select: none;
  border: 1px solid transparent;
  transition: transform 0.1s, box-shadow 0.1s, opacity 0.15s;
}
.ip-tile:hover {
  transform: scale(1.12);
  z-index: 2;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.25);
}
/* 临期/过期地址：黄色内描边提醒回收 */
.ip-tile.is-expiring {
  box-shadow: inset 0 0 0 2px #f59e0b;
}
.expiry-soon {
  color: #b45309;
}
.expiry-expired {
  color: #b91c1c;
  font-weight: 600;
}
.ip-tile.state-free {
  background: #f1f5f9;
  border-color: #e2e8f0;
  color: #64748b;
}
.ip-tile.state-allocated {
  background: #22c55e;
  border-color: #16a34a;
  color: #ffffff;
}
.ip-tile.state-observed {
  background: #f59e0b;
  border-color: #d97706;
  color: #ffffff;
}
.ip-tile.state-disabled {
  background: #334155;
  border-color: #1e293b;
  color: #ffffff;
}
.ip-tile.state-registered {
  background: #94a3b8;
  border-color: #64748b;
  color: #ffffff;
}
.ip-tile.state-reserved {
  background: #8b5cf6;
  border-color: #7c3aed;
  color: #ffffff;
}
.ip-tile.state-gateway {
  background: #0d9488;
  border-color: #0f766e;
  color: #ffffff;
}
.ip-tile.state-conflict {
  background: #ef4444;
  border-color: #dc2626;
  color: #ffffff;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.35);
}
.ip-tile.is-gateway {
  box-shadow: inset 0 0 0 2px rgba(255, 255, 255, 0.8);
}
/* IP 方块右键圆形菜单 */
.tile-menu-mask {
  position: fixed;
  inset: 0;
  z-index: 3000;
  background: rgba(15, 23, 42, 0.06);
}
.tile-menu-origin {
  position: fixed;
  width: 0;
  height: 0;
  z-index: 3001;
}
.tile-menu-center {
  position: absolute;
  left: 0;
  top: 0;
  width: 56px;
  height: 56px;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1px;
  background: #111827;
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.1;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.35);
  cursor: pointer;
  user-select: none;
}
.tile-menu-center small {
  font-size: 10px;
  font-weight: 400;
  opacity: 0.75;
}
.tile-menu-item {
  position: absolute;
  transform: translate(-50%, -50%);
  width: 68px;
  height: 68px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid #dbeafe;
  background: #ffffff;
  color: #1f2937;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.1;
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.18);
  transition: transform 0.12s ease, box-shadow 0.12s ease, border-color 0.12s ease, color 0.12s ease;
}
.tile-menu-item .el-icon {
  font-size: 19px;
}
.tile-menu-item:hover {
  transform: translate(-50%, -50%) scale(1.08);
  border-color: #93c5fd;
  color: #2563eb;
  box-shadow: 0 6px 20px rgba(37, 99, 235, 0.35);
  z-index: 2;
}
.tile-menu-item.primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 6px 20px rgba(37, 99, 235, 0.45);
}
.tile-menu-item.primary:hover {
  background: #1d4ed8;
  color: #ffffff;
}
.tile-menu-item.danger {
  color: #dc2626;
  border-color: #fecaca;
}
.tile-menu-item.danger:hover {
  color: #b91c1c;
  border-color: #fca5a5;
  box-shadow: 0 6px 20px rgba(220, 38, 38, 0.25);
}
.ip-tile.selected {
  outline: 2px solid #111827;
  outline-offset: 1px;
  transform: scale(1.08);
  z-index: 3;
}
.ip-tile.match {
  box-shadow: 0 0 0 2px #2563eb, 0 0 0 4px rgba(37, 99, 235, 0.25);
  z-index: 2;
}
.ip-tile.dim {
  opacity: 0.16;
}
.arp-bind-group {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px 10px;
  margin-bottom: 8px;
  background: #f8fafc;
}
.arp-bind-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 6px;
  font-size: 13px;
}
.arp-bind-cmd {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  background: #0f172a;
  color: #e2e8f0;
  font-family: Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  max-height: 220px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}
.arp-bind-result {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  background: #ecfdf5;
  color: #166534;
  font-size: 12.5px;
}
.arp-bind-result.bad {
  background: #fef2f2;
  color: #b91c1c;
}
</style>
