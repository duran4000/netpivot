<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">网络与设备</h2>
        <div class="page-subtitle">维护网络分组、设备台账与登录凭证；设备库用于采集任务，快照解析结果单独存放在数据仓库</div>
      </div>
      <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
    </div>

    <div class="flow-strip card">
      <span class="flow-label">首次配置顺序：</span>
      <span class="flow-step" :class="{ done: credentials.length > 0 }" @click="tab = 'credentials'">
        <b>1</b> 新增登录凭证
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" :class="{ done: networks.length > 0 }" @click="tab = 'networks'">
        <b>2</b> 新建网络分组
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" :class="{ done: devices.length > 0 }" @click="tab = 'devices'">
        <b>3</b> 添加纳管设备
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" @click="$router.push('/collect')">
        <b>4</b> 采集设备快照
      </span>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 设备 -->
      <el-tab-pane name="devices">
        <template #label>设备管理 <span class="tab-count">{{ devices.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <el-select v-model="deviceFilter.network_id" placeholder="全部网络" clearable style="width: 160px" @change="loadDevices">
            <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
          </el-select>
          <el-input v-model="deviceFilter.q" placeholder="搜索别名 / 名称 / IP / 厂商" clearable style="width: 210px" @keyup.enter="loadDevices" @clear="loadDevices">
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button @click="loadDevices">查询</el-button>
          <div class="flex1"></div>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchNet">批量设置网络</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchVendor">批量设置厂商</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchCred">批量设置凭证</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchAttach">设置为附属 IP</el-button>
          <el-button size="small" type="danger" plain :disabled="!selectedDevices.length" @click="batchDelete">
            批量删除 ({{ selectedDevices.length }})
          </el-button>
          <el-button size="small" plain @click="exportDevicesCsv">导出 CSV</el-button>
          <el-button size="small" plain @click="openCsvDialog">导入 CSV</el-button>
          <el-button size="small" plain @click="openDiscover">自动发现</el-button>
          <el-button size="small" plain @click="openDuplicates">重复检测</el-button>
          <el-button plain @click="openBatchAdd">批量添加</el-button>
          <el-button type="primary" :icon="Plus" @click="openDeviceDialog()">新建设备</el-button>
        </div>
        <el-table v-if="devices.length" :data="devices" size="small" v-loading="loading" @selection-change="(rows) => (selectedDevices = rows)">
          <el-table-column type="selection" width="42" />
          <el-table-column label="别名（友好名称）" width="160" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.alias" class="alias-text">{{ row.alias }}</span>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="name" label="名称" min-width="150" show-overflow-tooltip />
          <el-table-column prop="ip" label="IP 地址" width="130" />
          <el-table-column label="所属主设备" width="136">
            <template #default="{ row }">
              <el-tag v-if="row.parent_ip" size="small" type="warning" effect="plain" class="mono" title="该 IP 是主设备的附属 IP：不参与采集与分析，拓扑中挂在该主设备节点上展示">→ {{ row.parent_ip }}</el-tag>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="设备标识（唯一）" width="160">
            <template #default="{ row }">
              <span v-if="row.device_uid" class="mono uid-text" title="设备唯一标识，IP / 名称变化不改变；点击复制" @click="copyUid(row.device_uid)">{{ row.device_uid }}</span>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="vendor" label="厂商" width="90" />
          <el-table-column label="角色" width="96">
            <template #default="{ row }">
              <el-tag size="small" :color="roleColors[row.device_type] || '#dee2e6'" effect="dark" style="border: none; color: #111">
                {{ roleLabels[row.device_type] || row.device_type }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="凭证" width="104">
            <template #default="{ row }">{{ row.credential_name || 'default' }}</template>
          </el-table-column>
          <el-table-column label="所属网络" min-width="140">
            <template #default="{ row }">
              <el-tag v-for="n in row.network_names" :key="n" size="small" style="margin-right: 4px">{{ n }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="锁定" width="64">
            <template #default="{ row }">
              <el-tag size="small" :type="row.is_locked ? 'danger' : 'info'">{{ row.is_locked ? '是' : '否' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="description" label="描述" min-width="110" show-overflow-tooltip />
          <el-table-column label="操作" width="112" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openDeviceDialog(row)">编辑</el-button>
              <el-button link size="small" type="danger" @click="removeDevice(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无设备，添加设备后即可执行采集" :image-size="68">
          <el-button type="primary" :icon="Plus" @click="openDeviceDialog()">新建设备</el-button>
        </el-empty>
      </el-tab-pane>

      <!-- 网络 -->
      <el-tab-pane name="networks">
        <template #label>网络管理 <span class="tab-count">{{ networks.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">网络名称对应快照目录 &lt;快照根目录&gt;/&lt;网络名&gt;，请与设备侧命名保持一致</span>
          <div class="flex1"></div>
          <el-button type="primary" :icon="Plus" @click="openNetDialog()">新建网络</el-button>
        </div>
        <el-table v-if="networks.length" :data="networks" size="small" v-loading="loading">
          <el-table-column prop="name" label="网络名称" min-width="140" />
          <el-table-column prop="description" label="描述" min-width="160" show-overflow-tooltip />
          <el-table-column label="根设备" min-width="190" show-overflow-tooltip>
            <template #default="{ row }">
              <template v-if="row.root_ip">
                <span>{{ row.root_name || row.root_ip }}</span>
                <span class="mono muted"> {{ row.root_ip }}</span>
              </template>
              <span v-else class="muted">未设置</span>
            </template>
          </el-table-column>
          <el-table-column prop="device_count" label="纳管设备" width="90" />
          <el-table-column prop="parsed_devices" label="已解析设备" width="96" />
          <el-table-column label="快照目录" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.on_disk ? 'success' : 'info'">{{ row.on_disk ? '存在' : '无' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openNetDialog(row)">编辑</el-button>
              <el-button v-if="row.name !== 'default'" link size="small" type="danger" @click="removeNetwork(row)">删除</el-button>
              <el-tooltip v-else content="默认网络用于承载未指定归属的设备，不可删除或重命名" placement="top">
                <el-tag size="small" type="info" effect="plain">默认</el-tag>
              </el-tooltip>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无网络分组" :image-size="68">
          <el-button type="primary" :icon="Plus" @click="openNetDialog()">新建网络</el-button>
        </el-empty>
      </el-tab-pane>

      <!-- 凭证 -->
      <el-tab-pane name="credentials">
        <template #label>凭证管理 <span class="tab-count">{{ credentials.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">凭证用于 SSH / Telnet 登录设备采集；未指定凭证的设备将使用名为 default 的凭证</span>
          <div class="flex1"></div>
          <el-button type="primary" :icon="Plus" @click="openCredDialog()">新增凭证</el-button>
        </div>
        <el-table v-if="credentials.length" :data="credentials" size="small">
          <el-table-column prop="name" label="凭证名称" min-width="140" />
          <el-table-column label="协议" width="82">
            <template #default="{ row }">
              <el-tag size="small" :type="row.protocol === 'ssh' ? 'success' : 'info'">{{ row.protocol }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="username" label="用户名" min-width="110" />
          <el-table-column label="密码" min-width="110">
            <template #default="{ row }"><span class="mono">{{ mask(row.password) }}</span></template>
          </el-table-column>
          <el-table-column label="Secret" min-width="110">
            <template #default="{ row }"><span class="mono">{{ mask(row.secret) }}</span></template>
          </el-table-column>
          <el-table-column prop="description" label="描述" min-width="150" show-overflow-tooltip />
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openCredDialog(row)">编辑</el-button>
              <el-button link size="small" type="danger" @click="removeCred(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无登录凭证" :image-size="68">
          <el-button type="primary" :icon="Plus" @click="openCredDialog()">新增凭证</el-button>
        </el-empty>
      </el-tab-pane>
    </el-tabs>

    <!-- 网络弹窗 -->
    <el-dialog v-model="netDialog.visible" :title="netDialog.form.id ? '编辑网络' : '新建网络'" width="460px">
      <el-form label-width="90px">
        <el-form-item label="网络名称"><el-input v-model="netDialog.form.name" placeholder="例如 OA" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="netDialog.form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="根设备">
          <el-select v-model="netDialog.form.root_ip" filterable clearable :disabled="!netDialog.form.id"
            placeholder="可不设置，留空则按设备角色自动分层" style="width: 100%">
            <el-option v-for="d in netDialog.deviceOptions" :key="d.ip"
              :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
          </el-select>
          <div class="muted" style="font-size: 12px; line-height: 1.5; margin-top: 4px">
            网络拓扑以该设备为根进行分层布局，终端追踪也以它为参照展示接入路径；请先保存网络并添加设备后再设置。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="netDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="netDialog.saving" @click="saveNetwork">保存</el-button>
      </template>
    </el-dialog>

    <!-- 设备弹窗 -->
    <el-dialog v-model="deviceDialog.visible" :title="deviceDialog.form.id ? '编辑设备' : '新建设备'" width="560px">
      <el-form label-width="96px">
        <el-form-item v-if="deviceDialog.form.id" label="设备标识">
          <el-input :model-value="deviceDialog.form.device_uid" readonly class="mono" title="设备唯一标识（不可修改），点击可复制" @focus="copyUid(deviceDialog.form.device_uid)" />
        </el-form-item>
        <el-form-item label="设备名称"><el-input v-model="deviceDialog.form.name" placeholder="设备名称（留空使用 IP；采集解析后自动替换为 sysname）" /></el-form-item>
        <el-form-item label="设备别名"><el-input v-model="deviceDialog.form.alias" maxlength="100" placeholder="友好的中文名称，例如 一楼机房核心交换机（可空；展示时优先使用）" /></el-form-item>
        <el-form-item label="IP 地址"><el-input v-model="deviceDialog.form.ip" placeholder="192.168.1.1" /></el-form-item>
        <el-form-item label="所属主设备">
          <el-select v-model="deviceDialog.form.parent_ip" clearable filterable allow-create default-first-option
            placeholder="独立设备请留空；指定后本 IP 作为附属 IP 挂到该主设备，不参与采集与分析" style="width: 100%">
            <el-option v-for="d in dialogParentOptions" :key="d.ip" :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
          </el-select>
        </el-form-item>
        <el-form-item label="厂商">
          <el-select v-model="deviceDialog.form.vendor" filterable allow-create default-first-option style="width: 100%">
            <el-option v-for="v in vendorOptions" :key="v.value" :label="v.label" :value="v.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备角色">
          <el-select v-model="deviceDialog.form.device_type" style="width: 100%">
            <el-option v-for="(label, key) in roleLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="登录凭证">
          <el-select v-model="deviceDialog.form.credential_id" placeholder="使用 default 凭证" clearable style="width: 100%">
            <el-option v-for="c in credentials" :key="c.id" :label="`${c.name} (${c.protocol})`" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="所属网络">
          <el-select v-model="deviceDialog.form.network_ids" multiple placeholder="可多选" style="width: 100%">
            <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="跳过采集">
          <el-switch v-model="deviceDialog.form.is_locked" active-text="锁定，不参与采集" />
        </el-form-item>
        <el-form-item label="描述"><el-input v-model="deviceDialog.form.description" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="deviceDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="deviceDialog.saving" @click="saveDevice">保存</el-button>
      </template>
    </el-dialog>

    <!-- 凭证弹窗 -->
    <el-dialog v-model="credDialog.visible" :title="credDialog.form.id ? '编辑凭证' : '新增凭证'" width="500px">
      <el-form label-width="90px">
        <el-form-item label="名称"><el-input v-model="credDialog.form.name" placeholder="例如 default" /></el-form-item>
        <el-form-item label="协议">
          <el-radio-group v-model="credDialog.form.protocol">
            <el-radio-button value="ssh">SSH</el-radio-button>
            <el-radio-button value="telnet">Telnet</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="用户名"><el-input v-model="credDialog.form.username" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="credDialog.form.password" type="password" show-password /></el-form-item>
        <el-form-item label="Secret"><el-input v-model="credDialog.form.secret" type="password" show-password placeholder="提权密码（可空）" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="credDialog.form.description" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="credDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="credDialog.saving" @click="saveCred">保存</el-button>
      </template>
    </el-dialog>

    <!-- CSV 导入导出 -->
    <el-dialog v-model="csvDlg.visible" title="导入设备 CSV" width="640px">
      <div class="muted" style="margin-bottom: 8px">
        表头支持：<span class="mono">device_uid,ip,name,alias,vendor,device_type,description,network,is_locked,parent_ip</span>（ip 必填，其余可选；alias 为设备别名/友好中文名称；parent_ip 填写所属主设备的 IP 后，该 IP 作为附属 IP 挂到该主设备；优先按 device_uid、其次按 IP 匹配已有设备，因此 IP 或名称变化仍更新同一设备；network 不存在时自动创建并关联）。
      </div>
      <div class="toolbar-row" style="margin-bottom: 8px">
        <input type="file" accept=".csv,text/csv" @change="onCsvFile" />
        <span class="muted">或直接粘贴 CSV 内容到下方</span>
      </div>
      <el-input v-model="csvDlg.text" type="textarea" :rows="10" class="mono" placeholder="ip,name,alias,vendor,device_type,description,network&#10;10.0.0.1,SW-1,一楼接入交换机,huawei,access,接入交换机,OA" />
      <div v-if="csvDlg.result" class="muted" style="margin-top: 8px">
        导入完成：新增 {{ csvDlg.result.created }}，更新 {{ csvDlg.result.updated }}，关联网络 {{ csvDlg.result.linked }}，新建网络 {{ csvDlg.result.networks_created }}<span v-if="csvDlg.result.errors?.length">，错误 {{ csvDlg.result.errors.length }} 行（如第 {{ csvDlg.result.errors[0].line }} 行：{{ csvDlg.result.errors[0].error }}）</span>
      </div>
      <template #footer>
        <el-button @click="csvDlg.visible = false">关闭</el-button>
        <el-button type="primary" :loading="csvDlg.saving" @click="submitCsv">开始导入</el-button>
      </template>
    </el-dialog>

    <!-- 自动发现 -->
    <el-dialog v-model="disc.visible" title="自动发现未纳管设备" width="720px">
      <div class="toolbar-row" style="margin-bottom: 10px">
        <el-select v-model="disc.network_id" placeholder="选择所属网络（必选）" style="width: 200px">
          <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
        </el-select>
        <el-input v-model="disc.cidr" placeholder="CIDR 网段，例如 172.31.9.0/24（留空则使用所选网络唯一的 IPAM 子网）" style="width: 380px" />
        <el-input v-model="disc.timeout" placeholder="超时秒" style="width: 90px" />
        <el-button type="primary" :loading="disc.scanning" @click="runDiscover">开始扫描</el-button>
      </div>
      <div class="muted" style="margin-bottom: 8px">扫描方式：对网段内主机并发探测 TCP 22/23/80/443/161 端口，并与设备台账比对；不会对设备做登录或修改。</div>
      <template v-if="disc.result">
        <div class="toolbar-row" style="margin-bottom: 8px">
          <span>
            网段 <b class="mono">{{ disc.result.cidr }}</b>：存活 {{ (disc.result.items || []).length }} 台，已纳管 {{ discManagedCount() }} 台，未纳管 {{ discUnknownCount() }} 台
          </span>
          <el-tag v-if="disc.result.imported" size="small" type="success" effect="plain">本次已纳管 {{ disc.result.imported }} 台</el-tag>
          <el-button v-if="discUnknownCount()" size="small" type="primary" plain @click="importDiscovered">
            将未纳管设备批量导入台账（{{ discUnknownCount() }} 台）
          </el-button>
        </div>
        <el-table :data="disc.result.items" size="small" max-height="340">
          <el-table-column prop="ip" label="IP" width="140" />
          <el-table-column label="开放端口" min-width="140"><template #default="{ row }">{{ (row.ports || []).join(', ') }}</template></el-table-column>
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="row.managed ? 'success' : 'warning'">{{ row.attached_to ? `附属 ${row.attached_to}` : (row.managed ? (row.imported ? '本次已纳管' : '已纳管') : '未纳管') }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="推测类型" width="110"><template #default="{ row }">{{ row.guess || '-' }}</template></el-table-column>
          <el-table-column prop="mac" label="ARP MAC" width="150" />
          <el-table-column prop="vendor" label="厂商" width="100" />
        </el-table>
      </template>
      <template #footer><el-button @click="disc.visible = false">关闭</el-button></template>
    </el-dialog>

    <!-- 批量设置所属网络 -->
    <el-dialog v-model="batchNet.visible" title="批量设置所属网络" width="500px">
      <div class="muted" style="margin-bottom: 10px">已选择 {{ selectedDevices.length }} 台设备。可用于给“所属网络为空”的设备补齐网络归属。</div>
      <el-form label-width="96px">
        <el-form-item label="网络">
          <el-select v-model="batchNet.network_ids" multiple placeholder="选择网络（可多选）" style="width: 100%">
            <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="方式">
          <el-radio-group v-model="batchNet.mode">
            <el-radio value="set">仅保留所选网络（替换原归属，默认）</el-radio>
            <el-radio value="add">加入所选网络（保留原有归属）</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchNet.visible = false">取消</el-button>
        <el-button type="primary" :loading="batchNet.saving" @click="submitBatchNet">应用</el-button>
      </template>
    </el-dialog>

    <!-- 批量按 IP/网段添加设备 -->
    <el-dialog v-model="batchAdd.visible" title="批量添加设备（IP 列表 / 地址段）" width="660px">
      <div class="muted" style="margin-bottom: 8px">
        支持混合输入：单个 IP、逗号/换行分隔列表、末段范围 <span class="mono">192.168.1.3-6</span>、完整范围 <span class="mono">192.168.1.3-192.168.1.6</span>、CIDR 网段 <span class="mono">192.168.1.0/28</span> 或 <span class="mono">192.168.1.3/28</span>（按所在网段展开可用主机地址）。已存在的 IP 自动跳过。
      </div>
      <el-input
        v-model="batchAdd.ips_text"
        type="textarea"
        :rows="6"
        class="mono"
        placeholder="例如：&#10;192.168.1.1,192.168.1.4,192.168.1.200&#10;192.168.1.3-6&#10;192.168.10.0/29"
      />
      <el-form label-width="96px" style="margin-top: 12px">
        <el-form-item label="厂商">
          <el-select v-model="batchAdd.vendor" filterable allow-create default-first-option style="width: 100%">
            <el-option v-for="v in vendorOptions" :key="v.value" :label="v.label" :value="v.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备角色">
          <el-select v-model="batchAdd.device_type" style="width: 100%">
            <el-option v-for="(label, key) in roleLabels" :key="key" :label="label" :value="key" />
          </el-select>
        </el-form-item>
        <el-form-item label="登录凭证">
          <el-select v-model="batchAdd.credential_id" placeholder="使用 default 凭证" clearable style="width: 100%">
            <el-option v-for="c in credentials" :key="c.id" :label="`${c.name} (${c.protocol})`" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="所属网络">
          <el-select v-model="batchAdd.network_ids" multiple placeholder="可多选，之后按网络采集" style="width: 100%">
            <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="描述"><el-input v-model="batchAdd.description" placeholder="可选，批量写入所有新设备" /></el-form-item>
      </el-form>
      <div v-if="batchAdd.result" class="batch-result">
        <div>
          解析到 {{ batchAdd.result.ips.length }} 个 IP：新增 <b>{{ batchAdd.result.created }}</b> 台，已存在跳过 <b>{{ batchAdd.result.existing.length }}</b> 个<span v-if="batchAdd.result.errors.length">，无效 <b>{{ batchAdd.result.errors.length }}</b> 项</span>
        </div>
        <div v-if="batchAdd.result.errors.length" class="muted" style="margin-top: 4px">
          无效项：<span v-for="(e, i) in batchAdd.result.errors.slice(0, 8)" :key="i" style="margin-right: 8px"><span class="mono">{{ e.token }}</span>（{{ e.reason }}）</span>
          <span v-if="batchAdd.result.errors.length > 8">…</span>
        </div>
      </div>
      <template #footer>
        <el-button @click="batchAdd.visible = false">关闭</el-button>
        <el-button type="primary" :loading="batchAdd.saving" @click="submitBatchAdd">开始添加</el-button>
      </template>
    </el-dialog>

    <!-- 批量设置厂商 -->
    <el-dialog v-model="batchVendor.visible" title="批量设置厂商" width="460px">
      <div class="muted" style="margin-bottom: 10px">
        已选择 {{ selectedDevices.length }} 台设备。厂商会影响采集/命令执行时采用的设备驱动与命令模板（例如华为 Telnet 使用 huawei_telnet）。
      </div>
      <el-select v-model="batchVendor.vendor" filterable allow-create default-first-option placeholder="选择或输入厂商" style="width: 100%">
        <el-option v-for="v in vendorOptions" :key="v.value" :label="v.label" :value="v.value" />
      </el-select>
      <template #footer>
        <el-button @click="batchVendor.visible = false">取消</el-button>
        <el-button type="primary" :loading="batchVendor.saving" @click="submitBatchVendor">应用</el-button>
      </template>
    </el-dialog>

    <!-- 批量设置凭证 -->
    <el-dialog v-model="batchCred.visible" title="批量设置登录凭证" width="460px">
      <div class="muted" style="margin-bottom: 10px">已选择 {{ selectedDevices.length }} 台设备。留空表示清除单独指定的凭证，回退使用 default 凭证。</div>
      <el-select v-model="batchCred.credential_id" placeholder="使用 default 凭证" clearable style="width: 100%">
        <el-option v-for="c in credentials" :key="c.id" :label="`${c.name} (${c.protocol})`" :value="c.id" />
      </el-select>
      <template #footer>
        <el-button @click="batchCred.visible = false">取消</el-button>
        <el-button type="primary" :loading="batchCred.saving" @click="submitBatchCred">应用</el-button>
      </template>
    </el-dialog>

    <!-- 批量标记附属 IP -->
    <el-dialog v-model="batchAttach.visible" title="标记为设备附属 IP" width="520px">
      <div class="muted" style="margin-bottom: 10px; line-height: 1.6">
        已选择 {{ selectedDevices.length }} 台设备（{{ selectedDevices.map((d) => d.ip).join('、') }}）。<br />
        标记为附属 IP 后：这些 IP 归属于所选的主设备，不再参与采集与快照分析，不在网络拓扑图中单独成节点，而是在该主设备节点上显示（主 IP 后面附带附属 IP）。
      </div>
      <el-form label-width="96px">
        <el-form-item label="所属主设备">
          <el-select v-model="batchAttach.parent_ip" filterable allow-create default-first-option
            placeholder="选择或输入主设备的 IP" style="width: 100%">
            <el-option v-for="d in attachParentOptions" :key="d.ip" :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchAttach.visible = false">取消</el-button>
        <el-button plain type="warning" :loading="batchAttach.saving" @click="clearAttach">取消附属标记</el-button>
        <el-button type="primary" :loading="batchAttach.saving" @click="submitBatchAttach">设为附属 IP</el-button>
      </template>
    </el-dialog>

    <!-- 重复设备检测 -->
    <el-dialog v-model="dup.visible" title="疑似重复设备（硬件指纹匹配）" width="860px">
      <div class="muted" style="margin-bottom: 10px">
        系统通过序列号 / LLDP 机箱 ID / ARP 管理 MAC 判断不同设备记录是否属于同一台硬件（IP 与 sysname 同时变化也能识别）。合并后保留旧设备的唯一标识，并将其 IP、名称更新为新设备的最新值。
      </div>
      <div v-if="dup.loading" class="muted" style="padding: 12px 0">正在检测...</div>
      <el-empty v-else-if="!dup.items.length" description="未检测到重复设备" :image-size="60" />
      <div v-for="(it, i) in dup.items" :key="i" class="dup-card">
        <div class="dup-head">
          <b>{{ it.existing.name }}</b>
          <span class="mono muted">{{ it.existing.ip }}</span>
          <el-tag size="small" type="info" effect="plain">{{ it.existing.device_uid }}</el-tag>
          <span class="muted">⇄</span>
          <b>{{ it.duplicate.name }}</b>
          <span class="mono muted">{{ it.duplicate.ip }}</span>
          <el-tag size="small" type="info" effect="plain">{{ it.duplicate.device_uid }}</el-tag>
          <el-tag size="small" :type="it.confidence === 'high' ? 'danger' : 'warning'" effect="dark">{{ it.confidence === 'high' ? '高置信' : '中置信' }}</el-tag>
        </div>
        <div class="dup-fp">
          匹配指纹：
          <el-tag v-for="m in it.matched" :key="m.kind + m.value" size="small" effect="plain" style="margin-right: 6px">{{ m.label }}: {{ m.value }}</el-tag>
        </div>
        <el-button size="small" type="primary" plain :loading="dup.merging === it.duplicate.id" @click="mergeDup(it)">
          合并到旧设备（保留 {{ it.existing.name }} 的设备标识）
        </el-button>
      </div>
      <template #footer><el-button @click="dup.visible = false">关闭</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, Search, ArrowRight } from '@element-plus/icons-vue'
import { get, post, put, del, qs, readTextFileAuto, ROLE_COLORS, ROLE_LABELS } from '../api'
import { refreshOverview } from '../store'

const tab = ref('devices')
const loading = ref(false)
const networks = ref([])
const devices = ref([])
const credentials = ref([])
const selectedDevices = ref([])
const deviceFilter = reactive({ network_id: '', q: '' })
const roleColors = ROLE_COLORS
const roleLabels = ROLE_LABELS

const vendorOptions = [
  { value: 'huawei', label: '华为 / Hikvision' },
  { value: 'h3c', label: 'H3C / HP' },
  { value: 'cisco', label: '思科 Cisco' },
  { value: 'zte', label: '中兴 ZTE' },
  { value: 'tplink', label: 'TP-Link' },
  { value: 'linux', label: 'Linux' },
]

const netDialog = reactive({ visible: false, saving: false, form: {}, deviceOptions: [] })
const deviceDialog = reactive({ visible: false, saving: false, form: {} })
const credDialog = reactive({ visible: false, saving: false, form: {} })
const csvDlg = reactive({ visible: false, saving: false, text: '', result: null })
const dup = reactive({ visible: false, loading: false, items: [], merging: 0 })
const batchAdd = reactive({
  visible: false, saving: false, ips_text: '', vendor: 'huawei', device_type: 'access',
  credential_id: null, network_ids: [], description: '', result: null,
})
const batchCred = reactive({ visible: false, saving: false, credential_id: null })
const batchVendor = reactive({ visible: false, saving: false, vendor: 'huawei' })
const batchAttach = reactive({ visible: false, saving: false, parent_ip: '' })
const attachParentOptions = computed(() => {
  const ids = new Set(selectedDevices.value.map((d) => d.id))
  return devices.value.filter((d) => d.id && !d.parent_ip && !ids.has(d.id))
})
const dialogParentOptions = computed(() =>
  devices.value.filter((d) => d.id && !d.parent_ip && d.id !== deviceDialog.form.id && d.ip !== deviceDialog.form.ip),
)

function openBatchAttach() {
  Object.assign(batchAttach, { visible: true, saving: false, parent_ip: '' })
}
async function submitBatchAttach() {
  const parent = String(batchAttach.parent_ip || '').trim()
  if (!parent) return ElMessage.warning('请选择或输入主 IP')
  batchAttach.saving = true
  try {
    await post('/api/devices/batch', {
      action: 'attach',
      ids: selectedDevices.value.map((d) => d.id),
      value: parent,
    })
    ElMessage.success(`已将 ${selectedDevices.value.length} 台设备标记为 ${parent} 的附属 IP`)
    batchAttach.visible = false
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchAttach.saving = false
  }
}
async function clearAttach() {
  batchAttach.saving = true
  try {
    await post('/api/devices/batch', {
      action: 'detach',
      ids: selectedDevices.value.map((d) => d.id),
    })
    ElMessage.success(`已取消 ${selectedDevices.value.length} 台设备的附属 IP 标记`)
    batchAttach.visible = false
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchAttach.saving = false
  }
}

function openBatchAdd() {
  Object.assign(batchAdd, {
    visible: true, saving: false, ips_text: '', vendor: 'huawei', device_type: 'access',
    credential_id: null, description: '', result: null,
    network_ids: deviceFilter.network_id ? [deviceFilter.network_id] : (networks.value[0] ? [networks.value[0].id] : []),
  })
}
async function submitBatchAdd() {
  if (!batchAdd.ips_text.trim()) return ElMessage.warning('请输入 IP 地址或地址段')
  batchAdd.saving = true
  batchAdd.result = null
  try {
    const res = await post('/api/devices/batch-add', {
      ips_text: batchAdd.ips_text,
      vendor: batchAdd.vendor || 'huawei',
      device_type: batchAdd.device_type || 'access',
      credential_id: batchAdd.credential_id || null,
      network_ids: batchAdd.network_ids,
      description: batchAdd.description,
    })
    batchAdd.result = res
    ElMessage.success(`批量添加完成：新增 ${res.created} 台，跳过已存在 ${res.existing.length} 个`)
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchAdd.saving = false
  }
}
function openBatchVendor() {
  Object.assign(batchVendor, { visible: true, saving: false, vendor: 'huawei' })
}
async function submitBatchVendor() {
  const vendor = String(batchVendor.vendor || '').trim()
  if (!vendor) return ElMessage.warning('请选择或填写厂商')
  batchVendor.saving = true
  try {
    await post('/api/devices/batch', {
      action: 'vendor',
      ids: selectedDevices.value.map((d) => d.id),
      value: vendor,
    })
    ElMessage.success(`已为 ${selectedDevices.value.length} 台设备更新厂商`)
    batchVendor.visible = false
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchVendor.saving = false
  }
}
function openBatchCred() {
  Object.assign(batchCred, { visible: true, saving: false, credential_id: null })
}
async function submitBatchCred() {
  batchCred.saving = true
  try {
    await post('/api/devices/batch', {
      action: 'credential',
      ids: selectedDevices.value.map((d) => d.id),
      value: batchCred.credential_id || null,
    })
    ElMessage.success(`已为 ${selectedDevices.value.length} 台设备更新登录凭证`)
    batchCred.visible = false
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchCred.saving = false
  }
}
async function openDuplicates() {
  dup.visible = true
  dup.loading = true
  dup.items = []
  try {
    const net = networks.value.find((n) => n.id === deviceFilter.network_id)?.name || ''
    const res = await get(`/api/devices/duplicates${qs({ network: net })}`)
    dup.items = res.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dup.loading = false
  }
}
async function mergeDup(it) {
  try {
    await ElMessageBox.confirm(
      `确定将「${it.duplicate.name}」（${it.duplicate.ip}）合并到「${it.existing.name}」吗？将保留旧设备标识 ${it.existing.device_uid}，并把旧设备的 IP/名称更新为最新值。`,
      '合并重复设备', { type: 'warning', confirmButtonText: '确认合并', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  dup.merging = it.duplicate.id
  try {
    await post('/api/devices/merge', { keep_id: it.existing.id, drop_id: it.duplicate.id })
    ElMessage.success('已合并为同一台设备')
    await loadAll()
    refreshOverview().catch(() => {})
    await openDuplicates()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    dup.merging = 0
  }
}
const disc = reactive({ visible: false, cidr: '', timeout: '0.6', network_id: null, scanning: false, result: null })
function openDiscover() {
  disc.visible = true
  disc.result = null
  disc.cidr = ''
  disc.timeout = '0.6'
  disc.network_id = deviceFilter.network_id || (networks.value[0] ? networks.value[0].id : null)
}
function discNetworkName() {
  return networks.value.find((n) => n.id === disc.network_id)?.name || ''
}
function discUnknownCount() {
  return (disc.result?.items || []).filter((x) => !x.managed).length
}
function discManagedCount() {
  return (disc.result?.items || []).filter((x) => x.managed).length
}
async function runDiscover() {
  const net = discNetworkName()
  if (!net) return ElMessage.warning('请先选择设备所属网络')
  disc.scanning = true
  disc.result = null
  try {
    disc.result = await post('/api/discovery/scan', {
      network: net, cidr: disc.cidr.trim(), timeout: Number(disc.timeout) || 0.6,
    })
    if (!disc.result.found) ElMessage.info('扫描完成，未发现存活主机')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    disc.scanning = false
  }
}
async function importDiscovered() {
  const net = discNetworkName()
  if (!net) return ElMessage.warning('请先选择设备所属网络')
  const rows = (disc.result?.items || []).filter((x) => !x.managed)
  if (!rows.length) return
  const lines = ['ip,name,vendor,device_type,description,network']
  for (const r of rows) {
    lines.push(`${r.ip},${r.ip},huawei,unknown,自动发现（开放端口 ${(r.ports || []).join('/')}）,${net}`)
  }
  try {
    const res = await post('/api/assets/devices/import', { csv: lines.join('\n'), network: net })
    // 导入完成后不自动重新扫描：直接把本次成功导入的设备在扫描结果里标记为已纳管，保持小结准确
    const errorLines = new Set((res.errors || []).map((e) => e.line))
    let marked = 0
    rows.forEach((row, idx) => {
      if (!errorLines.has(idx + 2)) {
        row.managed = true
        row.imported = true
        marked += 1
      }
    })
    if (disc.result) {
      disc.result.imported = (disc.result.imported || 0) + marked
      disc.result.unknown = discUnknownCount()
    }
    const left = discUnknownCount()
    ElMessage.success(`本次已纳管 ${marked} 台（新增 ${res.created}，关联网络 ${net} ${res.linked} 台）${left ? `，仍有 ${left} 台未纳管` : ''}`)
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  }
}
const batchNet = reactive({ visible: false, saving: false, network_ids: [], mode: 'set' })
function openBatchNet() {
  Object.assign(batchNet, {
    visible: true, saving: false, mode: 'set',
    network_ids: deviceFilter.network_id ? [deviceFilter.network_id] : [],
  })
}
async function submitBatchNet() {
  if (!batchNet.network_ids.length) return ElMessage.warning('请至少选择一个网络')
  batchNet.saving = true
  try {
    await post('/api/devices/batch', {
      action: 'network',
      ids: selectedDevices.value.map((d) => d.id),
      network_ids: batchNet.network_ids,
      mode: batchNet.mode,
    })
    ElMessage.success(`已为 ${selectedDevices.value.length} 台设备更新所属网络`)
    batchNet.visible = false
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchNet.saving = false
  }
}

function openCsvDialog() {
  csvDlg.visible = true
  csvDlg.text = ''
  csvDlg.result = null
}
async function onCsvFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    csvDlg.text = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}
async function submitCsv() {
  if (!csvDlg.text.trim()) return ElMessage.warning('请选择文件或粘贴 CSV 内容')
  csvDlg.saving = true
  csvDlg.result = null
  try {
    const currentNet = networks.value.find((n) => n.id === deviceFilter.network_id)?.name || ''
    const res = await post('/api/assets/devices/import', { csv: csvDlg.text, network: currentNet })
    csvDlg.result = res
    ElMessage.success(`导入完成：新增 ${res.created}，更新 ${res.updated}`)
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    csvDlg.saving = false
  }
}
async function exportDevicesCsv() {
  try {
    const net = networks.value.find((n) => n.id === deviceFilter.network_id)?.name || ''
    const csvText = await get(`/api/assets/devices/export${qs({ network: net })}`)
    const blob = new Blob([csvText], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `netpivot-devices-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
    ElMessage.success('已导出当前筛选网络下的设备清单')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function mask(v) {
  if (!v) return '-'
  return '•'.repeat(Math.min(String(v).length, 8))
}

async function loadAll() {
  loading.value = true
  try {
    const [nets, creds] = await Promise.all([get('/api/networks'), get('/api/credentials')])
    networks.value = nets
    credentials.value = creds
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function loadDevices() {
  try {
    devices.value = await get(`/api/devices${qs({ network_id: deviceFilter.network_id, q: deviceFilter.q })}`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function openNetDialog(row) {
  netDialog.form = row ? { ...row, root_ip: row.root_ip || '' } : { name: '', description: '', root_ip: '' }
  netDialog.deviceOptions = []
  netDialog.visible = true
  if (row?.id) {
    try {
      const list = await get(`/api/devices${qs({ network_id: row.id })}`)
      netDialog.deviceOptions = (list || []).filter((d) => d.ip && !d.parent_ip)
    } catch {
      netDialog.deviceOptions = []
    }
  }
}
async function saveNetwork() {
  if (!String(netDialog.form.name || '').trim()) {
    ElMessage.warning('请输入网络名称')
    return
  }
  netDialog.saving = true
  try {
    if (netDialog.form.id) await put(`/api/networks/${netDialog.form.id}`, netDialog.form)
    else await post('/api/networks', netDialog.form)
    ElMessage.success('已保存')
    netDialog.visible = false
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    netDialog.saving = false
  }
}
async function removeNetwork(row) {
  try {
    await ElMessageBox.confirm(`确定删除网络「${row.name}」吗？关联的设备归属关系会一并移除，磁盘快照文件不会被删除。`, '删除确认', { type: 'warning' })
    await del(`/api/networks/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

function openDeviceDialog(row) {
  if (row) {
    deviceDialog.form = { ...row, parent_ip: row.parent_ip || '', is_locked: !!row.is_locked, network_ids: [...(row.network_ids || [])] }
  } else {
    deviceDialog.form = {
      name: '', alias: '', ip: '', device_uid: '', vendor: 'huawei', device_type: 'access', credential_id: null,
      network_ids: networks.value[0] ? [networks.value[0].id] : [], is_locked: false, description: '', parent_ip: '',
    }
  }
  deviceDialog.visible = true
}
async function copyUid(uid) {
  if (!uid) return
  try {
    await navigator.clipboard.writeText(uid)
    ElMessage.success(`已复制设备标识：${uid}`)
  } catch {
    ElMessage.info(`设备标识：${uid}`)
  }
}
async function saveDevice() {
  const f = deviceDialog.form
  if (!String(f.ip || '').trim()) {
    ElMessage.warning('请填写设备 IP')
    return
  }
  deviceDialog.saving = true
  try {
    if (f.id) await put(`/api/devices/${f.id}`, f)
    else await post('/api/devices', f)
    ElMessage.success('已保存')
    deviceDialog.visible = false
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deviceDialog.saving = false
  }
}
async function removeDevice(row) {
  try {
    await ElMessageBox.confirm(`确定删除设备「${row.name || row.ip}」吗？`, '删除确认', { type: 'warning' })
    await del(`/api/devices/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}
async function batchDelete() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedDevices.value.length} 台设备吗？`, '批量删除', { type: 'warning' })
    await post('/api/devices/batch', { action: 'delete', ids: selectedDevices.value.map((d) => d.id) })
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

function openCredDialog(row) {
  credDialog.form = row ? { ...row } : { name: '', protocol: 'ssh', username: '', password: '', secret: '', description: '' }
  credDialog.visible = true
}
async function saveCred() {
  credDialog.saving = true
  try {
    if (credDialog.form.id) await put(`/api/credentials/${credDialog.form.id}`, credDialog.form)
    else await post('/api/credentials', credDialog.form)
    ElMessage.success('已保存')
    credDialog.visible = false
    await loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    credDialog.saving = false
  }
}
async function removeCred(row) {
  try {
    await ElMessageBox.confirm(`确定删除凭证「${row.name}」吗？使用该凭证的设备将回退到 default 凭证。`, '删除确认', { type: 'warning' })
    await del(`/api/credentials/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

onMounted(loadAll)
</script>

<style scoped>
.uid-text {
  cursor: pointer;
  color: #2563eb;
  font-size: 12px;
  letter-spacing: 0.2px;
}
.uid-text:hover { text-decoration: underline; }
.alias-text { font-weight: 600; color: #0f766e; }
.dup-card { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; }
.dup-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.dup-fp { margin: 8px 0; font-size: 13px; }
.batch-result { margin-top: 10px; padding: 8px 10px; border-radius: 6px; background: #f0fdf4; border: 1px solid #bbf7d0; font-size: 13px; }
.flow-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 9px 14px;
  margin-bottom: 12px;
  background: #f8fafc;
}
.flow-label {
  font-size: 12px;
  color: #6b7280;
}
.flow-step {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #374151;
  padding: 3px 6px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}
.flow-step:hover {
  background: #e0edff;
  color: #1d4ed8;
}
.flow-step b {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #cbd5e1;
  color: #fff;
  font-size: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.flow-step.done b {
  background: #22c55e;
}
.flow-arrow {
  color: #cbd5e1;
  font-size: 12px;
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
  vertical-align: 1px;
}
:deep(.el-tabs__header) {
  margin-bottom: 12px;
}
</style>
