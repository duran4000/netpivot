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
          按快照观测统计 · 网关 {{ summary.gateway || 0 }} · 保留 {{ summary.reserved || 0 }} · 未登记占用 {{ summary.observed || 0 }}<template v-if="summary.registered"> · 仅登记参考 {{ summary.registered }}</template><template v-if="summary.out_of_subnet"> · 网段外台账 {{ summary.out_of_subnet }}</template>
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
            <el-input v-model="keyword" placeholder="高亮查找 IP / MAC / 主机名 / 使用人" clearable style="flex: 1; min-width: 220px">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <span v-if="keyword.trim()" class="muted">匹配 {{ matchedTileCount }} 个 IP</span>
          </div>

          <div class="legend-row">
            <span class="legend-item"><i class="sq state-free"></i>空闲</span>
            <span class="legend-item"><i class="sq state-allocated"></i>已分配 / 快照观测在用</span>
            <span class="legend-item"><i class="sq state-observed"></i>已观测未登记（占用）</span>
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
                <span v-if="selectedTile.is_gateway" class="muted">网关地址</span>
                <span class="muted">{{ selectedTile.network_name }} · {{ selectedTile.subnet_name || selectedTile.subnet_cidr }}</span>
              </div>
              <div class="tile-info-detail">
                <span v-if="selectedTile.owner || selectedTile.org">使用人：{{ [selectedTile.owner, selectedTile.org].filter(Boolean).join(' / ') }}</span>
                <span v-if="selectedTile.mac_display" class="mono">MAC {{ selectedTile.mac_display }}</span>
                <span v-if="selectedTile.hostname">主机名 {{ selectedTile.hostname }}</span>
                <span v-if="selectedTile.purpose">用途 {{ selectedTile.purpose }}</span>
                <span v-if="selectedTile.source_label">来源 {{ selectedTile.source_label }}<template v-if="selectedTile.request_id"> #{{ selectedTile.request_id }}</template></span>
                <span v-if="selectedTile.observed_mac_display || selectedTile.observed_hostname" class="muted">快照观测：{{ [selectedTile.observed_mac_display, selectedTile.observed_hostname].filter(Boolean).join(' / ') }}</span>
                <span v-if="selectedTile.note" class="muted">备注 {{ selectedTile.note }}</span>
              </div>
              <div v-if="selectedTile.conflict_messages?.length" class="tile-conflict">{{ selectedTile.conflict_messages.join('；') }}</div>
            </div>
            <div class="toolbar-row tile-info-actions">
              <template v-if="isAdmin">
                <el-button v-if="selectedTile.status === 'free'" size="small" type="primary" @click="openAllocate(selectedTile)">分配</el-button>
                <el-button v-if="selectedTile.status === 'free'" size="small" @click="openReserve(selectedTile)">保留</el-button>
                <el-button v-if="selectedTile.status === 'observed'" size="small" type="primary" @click="openAllocate(selectedTile)">登记归属</el-button>
                <el-button v-if="selectedTile.id && ['allocated', 'registered'].includes(selectedTile.status)" size="small" @click="openEdit(selectedTile)">编辑</el-button>
                <el-button v-if="selectedTile.id && selectedTile.status === 'reserved' && selectedTile.source !== 'auto'" size="small" @click="openEdit(selectedTile)">编辑</el-button>
                <el-button v-if="selectedTile.id && selectedTile.status !== 'free' && selectedTile.status !== 'observed' && selectedTile.source !== 'auto'" size="small" type="danger" plain @click="releaseIp(selectedTile)">
                  {{ selectedTile.status === 'registered' ? '删除登记' : '释放' }}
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
                  <span v-if="g.counts.registered" class="cc"><i class="sq state-registered"></i>{{ g.counts.registered }}</span>
                  <span v-if="g.counts.gateway" class="cc"><i class="sq state-gateway"></i>{{ g.counts.gateway }}</span>
                  <span class="cc"><i class="sq state-reserved"></i>{{ g.counts.reserved }}</span>
                  <span class="cc"><i class="sq state-free"></i>{{ g.counts.free }}</span>
                  <span v-if="g.counts.conflict" class="cc"><i class="sq state-conflict"></i>{{ g.counts.conflict }}</span>
                </div>
              </div>
              <div class="tile-grid">
                <div v-for="ip in g.ips" :key="ip.network_name + ip.ip_address"
                     class="ip-tile"
                     :class="['state-' + ip.tile_state, {
                       selected: isSelected(ip),
                       'is-gateway': ip.is_gateway,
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
          MAC 与快照不一致时，可选择「采纳快照 MAC」覆盖登记值，或「保留登记 MAC」忽略本次观测差异（快照观测值变化后会重新提示）；
          同一 MAC 绑定多个 IP 时，可「保留此 IP 绑定」并解除其他 IP 的绑定，或「解除此 IP 绑定」。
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
                <template v-else-if="row.type === 'duplicate_mac'">
                  <el-button link size="small" type="primary"
                             @click="resolveConflict(row, 'keep_only_this_mac', `确定只保留 ${row.ip_address} 与该 MAC（${fmtMac(row.mac_address)}）的绑定，并解除其他 IP 的 MAC 绑定吗？`)">保留此 IP 绑定</el-button>
                  <el-button link size="small"
                             @click="resolveConflict(row, 'unbind_this_mac', `确定解除 ${row.ip_address} 的 MAC 绑定（${fmtMac(row.mac_address)}）吗？`)">解除此 IP 绑定</el-button>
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
          <el-input v-model="mappingFilter.q" placeholder="搜索 IP / MAC / 使用人 / 单位" clearable style="flex: 1; min-width: 220px"
                    @keyup.enter="loadMappings(1)" @clear="loadMappings(1)">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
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
    <el-dialog v-model="subnetDialog.visible" :title="subnetDialog.form.id ? '编辑网段' : '新增网段'" width="560px">
      <el-form label-width="96px">
        <el-form-item label="所属网络">
          <el-select v-model="subnetDialog.form.network_name" placeholder="选择网络" filterable allow-create default-first-option style="width: 100%" :disabled="!!subnetDialog.form.id">
            <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
          </el-select>
        </el-form-item>
        <el-form-item label="网段名称">
          <el-input v-model="subnetDialog.form.name" placeholder="例如 办公终端网段" />
        </el-form-item>
        <el-form-item label="CIDR">
          <el-input v-model="subnetDialog.form.cidr" class="mono" placeholder="例如 192.168.1.0/24（至少 /20，最多 /30）" :disabled="!!subnetDialog.form.id" />
          <div class="hint">CIDR 创建后不可修改；网段范围过大可能影响列表性能。</div>
        </el-form-item>
        <el-form-item label="VLAN">
          <el-input v-model="subnetDialog.form.vlan" placeholder="例如 10" style="width: 160px" />
        </el-form-item>
        <el-form-item label="网关地址">
          <el-input v-model="subnetDialog.form.gateway" class="mono" placeholder="例如 192.168.1.1（自动保留）" />
        </el-form-item>
        <el-form-item label="保留地址">
          <el-input v-model="subnetDialog.form.reserved_ranges" placeholder="例如 192.168.1.10-192.168.1.20,192.168.1.254" />
          <div class="hint">多个范围用逗号分隔，支持单 IP 或 start-end 区间。</div>
        </el-form-item>
        <el-form-item label="用途">
          <el-input v-model="subnetDialog.form.purpose" placeholder="例如 办公终端 DHCP 段" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="subnetDialog.form.description" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="subnetDialog.form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="subnetDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="subnetDialog.saving" @click="saveSubnet">保存</el-button>
      </template>
    </el-dialog>

    <!-- 分配 / 登记 -->
    <el-dialog v-model="allocDialog.visible" :title="allocDialog.title" width="560px">
      <el-form label-width="96px">
        <el-form-item label="网络">
          <el-select v-model="allocDialog.form.network_name" placeholder="选择网络" filterable style="width: 100%" :disabled="allocDialog.locked">
            <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
          </el-select>
        </el-form-item>
        <el-form-item label="IP 地址">
          <el-input v-model="allocDialog.form.ip_address" class="mono" placeholder="例如 192.168.1.100" :disabled="allocDialog.locked" />
        </el-form-item>
        <el-form-item label="MAC 地址">
          <el-input v-model="allocDialog.form.mac_address" class="mono" placeholder="例如 00e0-fc09-bcf9（可空）" />
        </el-form-item>
        <el-form-item label="主机名">
          <el-input v-model="allocDialog.form.hostname" placeholder="主机名 / 设备名（可空）" />
        </el-form-item>
        <el-form-item label="使用人">
          <el-input v-model="allocDialog.form.owner" placeholder="使用人姓名" />
        </el-form-item>
        <el-form-item label="单位/部门">
          <el-input v-model="allocDialog.form.org" placeholder="单位或部门" />
        </el-form-item>
        <el-form-item label="联系电话">
          <el-input v-model="allocDialog.form.phone" placeholder="联系电话（可空）" />
        </el-form-item>
        <el-form-item label="用途">
          <el-input v-model="allocDialog.form.purpose" placeholder="用途说明" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="allocDialog.form.note" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="allocDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="allocDialog.saving" @click="saveAllocate">确认分配</el-button>
      </template>
    </el-dialog>

    <!-- 保留 -->
    <el-dialog v-model="reserveDialog.visible" title="保留 IP" width="500px">
      <el-form label-width="90px">
        <el-form-item label="IP 地址"><el-input :model-value="reserveDialog.form.ip_address" disabled class="mono" /></el-form-item>
        <el-form-item label="保留给"><el-input v-model="reserveDialog.form.owner" placeholder="使用人 / 保留对象（可空）" /></el-form-item>
        <el-form-item label="单位"><el-input v-model="reserveDialog.form.org" /></el-form-item>
        <el-form-item label="用途"><el-input v-model="reserveDialog.form.purpose" placeholder="例如 扩容预留 / 打印机固定地址" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="reserveDialog.form.note" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reserveDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="reserveDialog.saving" @click="saveReserve">确认保留</el-button>
      </template>
    </el-dialog>

    <!-- 编辑台账 -->
    <el-dialog v-model="editDialog.visible" title="编辑 IP 台账" width="560px">
      <el-form label-width="96px">
        <el-form-item label="IP 地址"><el-input :model-value="editDialog.form.ip_address" disabled class="mono" /></el-form-item>
        <el-form-item label="登记 MAC">
          <div class="toolbar-row" style="width: 100%">
            <el-input v-model="editDialog.form.mac_address" class="mono" placeholder="00e0-fc09-bcf9" style="flex: 1" />
            <el-button v-if="editDialog.original_mac" type="danger" plain @click="unbindInEdit">解绑 MAC</el-button>
          </div>
        </el-form-item>
        <el-form-item label="主机名"><el-input v-model="editDialog.form.hostname" /></el-form-item>
        <el-form-item label="使用人"><el-input v-model="editDialog.form.owner" /></el-form-item>
        <el-form-item label="单位/部门"><el-input v-model="editDialog.form.org" /></el-form-item>
        <el-form-item label="联系电话"><el-input v-model="editDialog.form.phone" /></el-form-item>
        <el-form-item label="用途"><el-input v-model="editDialog.form.purpose" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="editDialog.form.note" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="editDialog.saving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 导入 CSV -->
    <el-dialog v-model="importDialog.visible" title="导入 IP 台账（CSV）" width="620px">
      <el-form label-width="90px">
        <el-form-item label="目标网段">
          <el-select v-model="importDialog.subnet_id" placeholder="选择网段" style="width: 100%">
            <el-option v-for="s in subnets" :key="s.id" :label="`${s.network_name} / ${s.name || s.cidr}（${s.cidr}）`" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="选择文件">
          <input type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" @change="onImportFile" />
        </el-form-item>
        <el-form-item label="CSV 内容">
          <el-input v-model="importDialog.csv" type="textarea" :rows="9" class="mono"
                    placeholder="IP地址,MAC地址,设备名称,使用人,所属部门,联系电话&#10;10.0.0.10,00-e0-fc-00-00-10,host-a,张三,信息部,13800000000" />
          <div class="hint">
            自动识别表头（支持中英文列名与任意列顺序，如 IP地址 / MAC地址 / 设备名称 / 使用人 / 所属部门 / 联系电话，多余列自动忽略）与分隔符（逗号或 Excel 制表符），无需表头时按固定顺序 ip,mac,hostname,owner,org,purpose,note。导入数据作为「参考登记」，不会直接视为已分配/占用（是否占用以设备快照观测为准）；重复导入不会重复新增，已存在的 IP 会更新非空字段并计入「更新」；不在已配置网段内的 IP 仍会导入并作为提醒（不归属网段）；MAC 地址格式不正确会自动置空并继续导入；已被保留的 IP 会跳过并提醒。导入的使用人信息会同步到「IP-使用者对应」表。
          </div>
          <div class="hint">
            仅需导入 IP-使用者对应关系（无需选择网段、不影响 IP 分配状态）？
            <el-button link type="primary" size="small" @click="switchToMappingImport">前往「IP-使用者对应」导入</el-button>
          </div>
        </el-form-item>
      </el-form>
      <el-alert v-if="importDialog.result" :type="importDialog.result.failed ? 'warning' : 'success'" :closable="false" show-icon
        :title="importSummaryText(importDialog.result)"
        :description="(importDialog.result.errors || []).slice(0, 5).join('；')" style="margin-bottom: 8px" />
      <el-alert v-if="importDialog.result?.warnings?.length" type="info" :closable="false" show-icon
        :title="`提醒 ${importDialog.result.warning_count} 条（不影响导入）`"
        :description="importDialog.result.warnings.slice(0, 5).join('；')" style="margin-bottom: 8px" />
      <template #footer>
        <el-button @click="importDialog.visible = false">关闭</el-button>
        <el-button type="primary" :loading="importDialog.saving" @click="doImport">开始导入</el-button>
      </template>
    </el-dialog>

    <!-- 导入 IP-使用者对应关系 -->
    <el-dialog v-model="mappingImportDialog.visible" title="导入 IP-使用者对应关系（CSV）" width="680px">
      <div class="muted" style="margin-bottom: 8px">
        自动识别表头与分隔符（逗号 / Excel 制表符）：表头支持中英文 <span class="mono">IP、MAC、使用人、所属部门/单位、联系电话、网络、备注</span>（如 IP地址 / MAC地址 / 设备名称 / 使用人 / 所属部门 等任意列顺序均可识别，未知列如「是否开机」自动忽略；也支持无表头固定列顺序 <span class="mono">ip,mac,owner,org,phone,network,note</span>）。重复导入同一文件不会重复新增：同一网络下同一 IP 再次导入会更新非空字段（计入「更新」），并同步到 IP 台账中的使用人信息。选择文件时自动识别 UTF-8 / GBK（Excel 默认 ANSI 编码）避免乱码。
      </div>
      <el-form label-width="90px">
        <el-form-item label="默认网络">
          <el-select v-model="mappingImportDialog.network" placeholder="留空表示不限网络（全局对应）" clearable filterable allow-create style="width: 100%">
            <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
          </el-select>
          <div class="hint">CSV 中「网络」列优先；未填写时使用此处所选网络，留空则为全局对应关系（适用于任意网络）。</div>
        </el-form-item>
        <el-form-item label="选择文件">
          <input type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" @change="onMappingImportFile" />
        </el-form-item>
        <el-form-item label="CSV 内容">
          <el-input v-model="mappingImportDialog.csv" type="textarea" :rows="9" class="mono"
                    placeholder="是否开机&#9;IP地址&#9;MAC地址&#9;设备名称&#9;使用人&#9;所属部门&#9;联系电话&#10;开机&#9;192.168.1.10&#9;00e0-fc09-bcf9&#9;PC-A&#9;张三&#9;信息部&#9;13800000000" />
          <div class="hint">支持直接粘贴 Excel 表格（制表符分隔）或 CSV（逗号分隔）；「是否开机」「设备名称」等无关列会自动忽略。</div>
        </el-form-item>
      </el-form>
      <el-alert v-if="mappingImportDialog.result" :type="mappingImportDialog.result.failed ? 'warning' : 'success'" :closable="false" show-icon
        :title="`导入完成：共 ${mappingImportDialog.result.total} 行，新增 ${mappingImportDialog.result.created}，更新 ${mappingImportDialog.result.updated}，失败 ${mappingImportDialog.result.failed}${mappingImportDialog.result.warning_count ? `，提醒 ${mappingImportDialog.result.warning_count} 条` : ''}`"
        :description="(mappingImportDialog.result.errors || []).slice(0, 5).join('；')" style="margin-bottom: 8px" />
      <el-alert v-if="mappingImportDialog.result?.warnings?.length" type="info" :closable="false" show-icon
        :title="`提醒 ${mappingImportDialog.result.warning_count} 条（不影响导入）`"
        :description="mappingImportDialog.result.warnings.slice(0, 5).join('；')" style="margin-bottom: 8px" />
      <template #footer>
        <el-button @click="mappingImportDialog.visible = false">关闭</el-button>
        <el-button type="primary" :loading="mappingImportDialog.saving" @click="doMappingImport">开始导入</el-button>
      </template>
    </el-dialog>

    <!-- 编辑 IP-使用者对应 -->
    <el-dialog v-model="mappingDialog.visible" :title="mappingDialog.form.id ? '编辑 IP-使用者对应' : '新增 IP-使用者对应'" width="520px">
      <el-form label-width="90px">
        <el-form-item label="网络">
          <el-select v-model="mappingDialog.form.network_name" placeholder="留空表示不限网络（全局）" clearable filterable allow-create style="width: 100%">
            <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
          </el-select>
        </el-form-item>
        <el-form-item label="IP 地址"><el-input v-model="mappingDialog.form.ip_address" class="mono" placeholder="例如 192.168.1.10" /></el-form-item>
        <el-form-item label="MAC 地址"><el-input v-model="mappingDialog.form.mac_address" class="mono" placeholder="例如 00e0-fc09-bcf9（可空）" /></el-form-item>
        <el-form-item label="使用人"><el-input v-model="mappingDialog.form.owner" placeholder="使用人姓名" /></el-form-item>
        <el-form-item label="单位"><el-input v-model="mappingDialog.form.org" placeholder="使用人单位 / 部门" /></el-form-item>
        <el-form-item label="联系电话"><el-input v-model="mappingDialog.form.phone" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="mappingDialog.form.note" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="mappingDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="mappingDialog.saving" @click="saveMapping">保存</el-button>
      </template>
    </el-dialog>

    <!-- 批量修改对应关系所属单位 -->
    <el-dialog v-model="mappingBatchDialog.visible" title="批量修改所属单位" width="460px">
      <div class="muted" style="margin-bottom: 10px">
        已选择 {{ mappingSelectedCount }} 条对应关系，将统一修改其「所属单位 / 部门」，并同步更新 IP 台账中的单位信息。
      </div>
      <el-form label-width="90px">
        <el-form-item label="所属单位">
          <el-input v-model="mappingBatchDialog.org" placeholder="请输入单位 / 部门名称" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="mappingBatchDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="mappingBatchDialog.saving" @click="submitBatchMappingOrg">应用</el-button>
      </template>
    </el-dialog>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detail.visible" title="IP 详情" size="520px" destroy-on-close>
      <div v-if="detail.data" class="detail-body">
        <div class="detail-ip">
          <span class="mono">{{ detail.data.ip.ip_address }}</span>
          <el-tag size="small" :type="statusType(detail.data.ip.status)">{{ detail.data.ip.status_label }}</el-tag>
          <el-tag v-for="c in detail.data.ip.conflict_messages" :key="c" size="small" type="danger" effect="plain">{{ c }}</el-tag>
        </div>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="网络 / 网段">{{ detail.data.ip.network_name }} · {{ detail.data.ip.subnet_name || detail.data.ip.subnet_cidr || '未归属网段' }}</el-descriptions-item>
          <el-descriptions-item label="登记 MAC">{{ detail.data.ip.mac_display || '-' }}</el-descriptions-item>
          <el-descriptions-item label="主机名">{{ detail.data.ip.hostname || '-' }}</el-descriptions-item>
          <el-descriptions-item label="使用人 / 单位">{{ [detail.data.ip.owner, detail.data.ip.org].filter(Boolean).join(' / ') || '-' }}</el-descriptions-item>
          <el-descriptions-item label="联系电话">{{ detail.data.ip.phone || '-' }}</el-descriptions-item>
          <el-descriptions-item label="用途 / 备注">{{ [detail.data.ip.purpose, detail.data.ip.note].filter(Boolean).join(' · ') || '-' }}</el-descriptions-item>
          <el-descriptions-item label="来源 / 关联申请">{{ detail.data.ip.source_label || '-' }}<span v-if="detail.data.ip.request_id"> · 申请 #{{ detail.data.ip.request_id }}</span></el-descriptions-item>
          <el-descriptions-item label="快照观测">
            {{ detail.data.ip.observed_mac_display || '无观测 MAC' }}
            <span v-if="detail.data.ip.observed_hostname"> / {{ detail.data.ip.observed_hostname }}</span>
            <span v-if="detail.data.ip.observed_at" class="muted">（{{ detail.data.ip.observed_at }}）</span>
          </el-descriptions-item>
          <el-descriptions-item label="分配 / 更新时间">{{ detail.data.ip.assigned_at || '-' }} / {{ detail.data.ip.updated_at || '-' }}（{{ detail.data.ip.updated_by || '-' }}）</el-descriptions-item>
        </el-descriptions>

        <div class="detail-sub">接入定位与快捷操作</div>
        <div v-if="detail.terminal" class="detail-terminal">
          <div class="dt-line">
            <el-tag size="small" :type="detail.terminal.edge_kind === 'access' ? 'success' : 'warning'">
              {{ detail.terminal.edge_kind === 'unmanaged' ? '对端未纳管设备' : detail.terminal.is_edge ? '末端接入端口' : detail.terminal.type === 'L3_Gateway' ? '三层网关' : '上联/互联端口' }}
            </el-tag>
            <span><b>{{ detail.terminal.switch_name }}</b>（<span class="mono">{{ detail.terminal.switch_ip }}</span>）</span>
            <span class="mono">{{ detail.terminal.interface || '-' }}</span>
            <span class="muted">VLAN {{ detail.terminal.vlan || '-' }}</span>
          </div>
          <div v-if="detail.terminal.port_desc" class="muted">端口描述：{{ detail.terminal.port_desc }}</div>
        </div>
        <div v-else class="muted" style="margin-bottom: 8px">未从快照定位到接入端口（可能未对账或该 IP 未接入纳管设备）</div>
        <div class="toolbar-row" style="margin-bottom: 6px">
          <el-button size="small" plain type="primary" @click="goTerminalFromDetail">终端接入拓扑</el-button>
          <el-button size="small" plain @click="goDiagnoseFromDetail">一键排障</el-button>
          <el-button v-if="detail.terminal?.switch_ip" size="small" plain @click="goPortsFromDetail">设备端口面板</el-button>
          <el-button size="small" plain @click="goTopologyFromDetail">打开网络拓扑</el-button>
        </div>

        <template v-if="detail.data.request">
          <div class="detail-sub">关联网络申请</div>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="申请编号">#{{ detail.data.request.id }}（{{ detail.data.request.status }}）</el-descriptions-item>
            <el-descriptions-item label="申请人">{{ detail.data.request.requester_name }}（{{ detail.data.request.requester_username }}）</el-descriptions-item>
            <el-descriptions-item label="类型">{{ detail.data.request.request_type }} · {{ detail.data.request.network_name }}</el-descriptions-item>
            <el-descriptions-item label="用途">{{ detail.data.request.purpose || '-' }}</el-descriptions-item>
            <el-descriptions-item label="审批意见">{{ detail.data.request.review_note || '-' }}</el-descriptions-item>
          </el-descriptions>
        </template>

        <div class="detail-sub">操作历史</div>
        <div v-if="detail.data.history.length" class="history-list">
          <div v-for="h in detail.data.history" :key="h.id" class="history-item">
            <div class="history-head">
              <el-tag size="small" effect="plain">{{ historyActionLabel(h.action) }}</el-tag>
              <span class="muted">{{ h.created_at }} · {{ h.operator || 'system' }}</span>
            </div>
            <div class="history-detail">{{ h.detail }}</div>
          </div>
        </div>
        <div v-else class="muted">暂无操作历史</div>
      </div>
      <el-empty v-else description="加载中..." />
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, Download, Upload, Search, Aim, CopyDocument, View, Edit, Delete } from '@element-plus/icons-vue'
import { get, post, put, del, qs, readTextFileAuto } from '../api'
import { appState, refreshOverview } from '../store'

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
const conflicts = ref([])
const conflictFilter = ref('')
const conflictLoading = ref(false)
const conflictPage = ref(1)
const conflictPageSize = 50

const subnetDialog = reactive({ visible: false, saving: false, form: {} })
const allocDialog = reactive({ visible: false, saving: false, locked: false, title: '分配 IP', form: {} })
const reserveDialog = reactive({ visible: false, saving: false, form: {} })
const editDialog = reactive({ visible: false, saving: false, original_mac: '', form: {} })
const importDialog = reactive({ visible: false, saving: false, subnet_id: null, csv: '', result: null })
const detail = reactive({ visible: false, data: null, terminal: null })
const mappings = ref([])
const mappingLoading = ref(false)
const mappingTotal = ref(0)
const mappingPage = ref(1)
const mappingPageSize = 20
const mappingFilter = reactive({ network: '', q: '' })
const mappingImportDialog = reactive({ visible: false, saving: false, network: '', csv: '', result: null })
const mappingDialog = reactive({ visible: false, saving: false, form: {} })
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
    if (row.status === 'free') {
      items.push({ key: 'allocate', label: '分配', icon: Edit, run: () => openAllocate(row) })
    } else if (row.status === 'observed') {
      items.push({ key: 'register', label: '登记归属', icon: Edit, run: () => openAllocate(row) })
    } else if (['allocated', 'registered'].includes(row.status)
      || (row.status === 'reserved' && row.source !== 'auto')) {
      items.push({ key: 'edit', label: '编辑', icon: Edit, run: () => openEdit(row) })
    }
    if (row.id && row.status !== 'free' && row.status !== 'observed' && row.source !== 'auto') {
      items.push({
        key: 'release', label: row.status === 'registered' ? '删登记' : '释放', icon: Delete, danger: true,
        run: () => releaseIp(row),
      })
    }
  }
  return items
})
const mappingTableRef = ref(null)
let syncingMappingSelection = false
const mappingSelectedCount = computed(() => (allMatchingSelected.value ? mappingTotal.value : mappingSelected.value.length))
const mappingBatchDialog = reactive({ visible: false, saving: false, org: '' })

function importSummaryText(r) {
  if (!r) return ''
  const parts = [`新增 ${r.imported ?? 0} 条`, `更新 ${r.updated ?? 0} 条`]
  if (r.skipped) parts.push(`跳过 ${r.skipped} 条`)
  parts.push(`失败 ${r.failed ?? 0} 条`)
  if (r.warning_count) parts.push(`提醒 ${r.warning_count} 条`)
  return `导入完成：${parts.join('，')}`
}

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
  registered: '仅登记（参考，未观测）', reserved: '保留地址', gateway: '网关（自动保留）', conflict: '冲突 / 异常',
}
const TILE_STATE_TYPES = {
  free: 'info', allocated: 'success', observed: 'warning', registered: 'info',
  reserved: 'warning', gateway: 'primary', conflict: 'danger',
}

function tileStateLabel(s) {
  return TILE_STATE_LABELS[s] || s
}
function tileTagType(s) {
  return TILE_STATE_TYPES[s] || 'info'
}
function statusType(s) {
  return { free: 'info', allocated: 'primary', reserved: 'warning', observed: 'warning', registered: 'info' }[s] || 'info'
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
  if (ip.is_gateway) lines.push('网关地址（自动保留）')
  if (ip.owner || ip.org) lines.push(`使用人：${[ip.owner, ip.org].filter(Boolean).join(' / ')}`)
  if (ip.mac_display) lines.push(`登记 MAC：${ip.mac_display}`)
  if (ip.hostname) lines.push(`主机名：${ip.hostname}`)
  if (ip.purpose) lines.push(`用途：${ip.purpose}`)
  if (ip.observed_mac_display || ip.observed_hostname) {
    lines.push(`快照观测：${[ip.observed_mac_display, ip.observed_hostname].filter(Boolean).join(' / ')}`)
  }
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
function historyActionLabel(a) {
  return {
    allocate: '分配', reserve: '保留', release: '释放', bind: '绑定 MAC', unbind: '解绑 MAC', update: '修改台账',
    register: '登记参考',
  }[a] || a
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
async function resolveConflict(row, action, confirmText) {
  if (confirmText) {
    try {
      await ElMessageBox.confirm(confirmText, '冲突处理', { type: 'warning' })
    } catch {
      return
    }
  }
  try {
    const res = await post('/api/ipam/conflicts/resolve', { ip_id: row.row_id, action })
    ElMessage.success(res.message || '已处理')
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function reloadAll() {
  loading.value = true
  try {
    await loadNetworks()
    await Promise.all([loadSummary(), loadSubnets(), loadGrid()])
    if (tab.value === 'conflicts') await loadConflicts()
    if (tab.value === 'users') await loadMappings()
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
  if (row) {
    subnetDialog.form = { ...row }
  } else {
    subnetDialog.form = {
      network_name: filter.network || networks.value[0] || '', name: '', cidr: '', vlan: '', gateway: '',
      reserved_ranges: '', purpose: '', description: '', enabled: true,
    }
  }
  subnetDialog.visible = true
}
async function saveSubnet() {
  const f = subnetDialog.form
  if (!f.network_name || !String(f.cidr || '').trim()) {
    ElMessage.warning('请填写网络与 CIDR')
    return
  }
  subnetDialog.saving = true
  try {
    if (f.id) await put(`/api/ipam/subnets/${f.id}`, f)
    else await post('/api/ipam/subnets', f)
    ElMessage.success('网段已保存')
    subnetDialog.visible = false
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    subnetDialog.saving = false
  }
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

function openAllocate(row, preset) {
  const base = preset || row || {}
  const isEmpty = !row || row.status === 'free'
  allocDialog.title = row && row.status === 'observed' ? `登记占用 ${row.ip_address}` : '分配 IP'
  allocDialog.locked = !!(row && row.status === 'observed')
  const obsMac = row?.observed_mac || ''
  const obsHost = row?.observed_hostname || ''
  allocDialog.form = {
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
  allocDialog.form = {
    network_name: c.network_name, ip_address: c.ip_address,
    mac_address: c.observed_mac || '', hostname: c.observed_hostname || '',
    owner: '', org: '', phone: '', purpose: '', note: '',
  }
  allocDialog.visible = true
}
async function saveAllocate() {
  const f = allocDialog.form
  if (!f.network_name || !f.ip_address) {
    ElMessage.warning('请填写网络与 IP 地址')
    return
  }
  allocDialog.saving = true
  try {
    await post('/api/ipam/ips/allocate', f)
    ElMessage.success('已写入 IP 台账')
    allocDialog.visible = false
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    allocDialog.saving = false
  }
}

function openReserve(row) {
  reserveDialog.form = { network_name: row.network_name, ip_address: row.ip_address, owner: '', org: '', purpose: '', note: '' }
  reserveDialog.visible = true
}
async function saveReserve() {
  reserveDialog.saving = true
  try {
    await post('/api/ipam/ips/reserve', reserveDialog.form)
    ElMessage.success('已保留')
    reserveDialog.visible = false
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reserveDialog.saving = false
  }
}

function openEdit(row) {
  editDialog.form = {
    id: row.id, ip_address: row.ip_address, mac_address: row.mac_display || '',
    hostname: row.hostname, owner: row.owner, org: row.org, phone: row.phone, purpose: row.purpose, note: row.note,
  }
  editDialog.original_mac = row.mac_display || ''
  editDialog.visible = true
}
async function saveEdit() {
  if (!editDialog.form.id) return
  editDialog.saving = true
  try {
    await put(`/api/ipam/ips/${editDialog.form.id}`, {
      mac_address: editDialog.form.mac_address, hostname: editDialog.form.hostname, owner: editDialog.form.owner,
      org: editDialog.form.org, phone: editDialog.form.phone, purpose: editDialog.form.purpose, note: editDialog.form.note,
    })
    ElMessage.success('已保存')
    editDialog.visible = false
    await reloadAll()
    if (detail.visible && detail.data?.ip.id === editDialog.form.id) await loadDetail(editDialog.form.id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    editDialog.saving = false
  }
}
async function unbindInEdit() {
  if (!editDialog.form.id) return
  try {
    await post(`/api/ipam/ips/${editDialog.form.id}/unbind`, {})
    ElMessage.success('已解绑 MAC')
    editDialog.form.mac_address = ''
    editDialog.original_mac = ''
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function releaseIp(row) {
  try {
    const isRegistered = row.status === 'registered'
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

async function loadDetail(id) {
  detail.visible = true
  detail.data = null
  detail.terminal = null
  try {
    detail.data = await get(`/api/ipam/ips/${id}`)
    try {
      const ip = detail.data.ip.ip_address
      const net = detail.data.ip.network_name
      const q = ip || detail.data.ip.observed_mac_display || ''
      if (q) {
        const res = await get(`/api/analysis/terminal${qs({ q, network: net })}`)
        const rows = res.results || []
        detail.terminal = rows.find((r) => r.is_edge) || rows[0] || null
      }
    } catch {
      detail.terminal = null
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function goTerminalFromDetail() {
  if (!detail.data?.ip) return
  router.push({ path: '/terminal', query: { q: detail.data.ip.ip_address, network: detail.data.ip.network_name } })
}
function goDiagnoseFromDetail() {
  if (!detail.data?.ip) return
  router.push({ path: '/diagnose', query: { q: detail.data.ip.ip_address, network: detail.data.ip.network_name } })
}
function goPortsFromDetail() {
  if (!detail.terminal?.switch_ip) return
  router.push({ path: '/ports', query: { network: detail.data.ip.network_name, device: detail.terminal.switch_ip, ...(detail.terminal.interface ? { port: detail.terminal.interface } : {}) } })
}
function goTopologyFromDetail() {
  if (!detail.data?.ip) return
  router.push({ path: '/topology', query: { network: detail.data.ip.network_name, focus: detail.data.ip.ip_address } })
}
async function openDetail(id) {
  await loadDetail(id)
}

function openImport() {
  importDialog.subnet_id = filter.subnetId || subnets.value[0]?.id || null
  importDialog.csv = ''
  importDialog.result = null
  importDialog.visible = true
}
async function onImportFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    importDialog.csv = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}
async function doImport() {
  if (!importDialog.subnet_id) {
    ElMessage.warning('请选择目标网段')
    return
  }
  if (!importDialog.csv.trim()) {
    ElMessage.warning('请粘贴 CSV 内容或选择文件')
    return
  }
  importDialog.saving = true
  try {
    importDialog.result = await post('/api/ipam/ips/import', { subnet_id: importDialog.subnet_id, csv: importDialog.csv })
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    importDialog.saving = false
  }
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
  mappingImportDialog.network = mappingFilter.network || ''
  mappingImportDialog.csv = ''
  mappingImportDialog.result = null
  mappingImportDialog.visible = true
}
function switchToMappingImport() {
  const csv = importDialog.csv
  importDialog.visible = false
  tab.value = 'users'
  mappingFilter.network = filter.network || ''
  mappingImportDialog.network = filter.network || ''
  mappingImportDialog.csv = csv || ''
  mappingImportDialog.result = null
  mappingImportDialog.visible = true
  loadMappings(1)
}
async function onMappingImportFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    mappingImportDialog.csv = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}
async function doMappingImport() {
  if (!mappingImportDialog.csv.trim()) {
    ElMessage.warning('请粘贴 CSV 内容或选择文件')
    return
  }
  mappingImportDialog.saving = true
  try {
    mappingImportDialog.result = await post('/api/ipam/user-mappings/import', {
      csv: mappingImportDialog.csv, network: mappingImportDialog.network || undefined,
    })
    const r = mappingImportDialog.result
    ElMessage.success(`导入完成：新增 ${r.created}，更新 ${r.updated}，失败 ${r.failed}`)
    mappingPage.value = 1
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    mappingImportDialog.saving = false
  }
}
function openMappingDialog(row) {
  mappingDialog.form = row
    ? {
      id: row.id, network_name: row.network_name || '', ip_address: row.ip_address,
      mac_address: row.mac_display || '', owner: row.owner || '', org: row.org || '',
      phone: row.phone || '', note: row.note || '',
    }
    : { network_name: mappingFilter.network || '', ip_address: '', mac_address: '', owner: '', org: '', phone: '', note: '' }
  mappingDialog.visible = true
}
async function saveMapping() {
  const f = mappingDialog.form
  if (!String(f.ip_address || '').trim()) {
    ElMessage.warning('请填写 IP 地址')
    return
  }
  mappingDialog.saving = true
  try {
    if (f.id) await put(`/api/ipam/user-mappings/${f.id}`, f)
    else await post('/api/ipam/user-mappings', f)
    ElMessage.success('已保存')
    mappingDialog.visible = false
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    mappingDialog.saving = false
  }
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
  mappingBatchDialog.org = ''
  mappingBatchDialog.visible = true
}
async function submitBatchMappingOrg() {
  if (!mappingBatchDialog.org.trim()) {
    ElMessage.warning('请输入所属单位 / 部门名称')
    return
  }
  mappingBatchDialog.saving = true
  try {
    const res = await post('/api/ipam/user-mappings/batch', {
      action: 'update',
      ...batchSelectionPayload(),
      fields: { org: mappingBatchDialog.org.trim() },
    })
    ElMessage.success(`已修改 ${res.affected ?? 0} 条对应关系的所属单位`)
    mappingBatchDialog.visible = false
    await reloadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    mappingBatchDialog.saving = false
  }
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
}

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
  await reloadAll()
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
.detail-terminal {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fbfcfe;
  padding: 8px 10px;
  margin-bottom: 8px;
  font-size: 12px;
}
.dt-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 3px;
}
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.detail-ip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 17px;
  font-weight: 600;
  color: #111827;
}
.detail-sub {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-top: 4px;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.history-item {
  border: 1px solid #eef1f5;
  border-radius: 8px;
  padding: 8px 10px;
  background: #fbfcfe;
}
.history-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  flex-wrap: wrap;
}
.history-detail {
  font-size: 12.5px;
  color: #374151;
  line-height: 1.6;
  word-break: break-all;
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
  display: grid;
  grid-template-columns: repeat(16, minmax(0, 1fr));
  gap: 4px;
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
</style>
