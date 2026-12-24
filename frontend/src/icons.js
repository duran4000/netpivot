import {
  Bell, Box, Compass, Cpu, DataAnalysis, DataBoard, DocumentAdd, DocumentChecked,
  Download, FirstAidKit, FolderOpened, FullScreen, Grid, MapLocation, Monitor,
  Odometer, Position, RefreshRight, Setting, Share, Tickets, Tools, UserFilled,
} from '@element-plus/icons-vue'

// 路由菜单的图标以字符串配置，这里显式映射，避免为了动态图标全量注册所有图标。
const MENU_ICONS = {
  Bell,
  Box,
  Compass,
  Cpu,
  DataAnalysis,
  DataBoard,
  DocumentAdd,
  DocumentChecked,
  Download,
  FirstAidKit,
  FolderOpened,
  FullScreen,
  Grid,
  MapLocation,
  Monitor,
  Odometer,
  Position,
  RefreshRight,
  Setting,
  Share,
  Tickets,
  Tools,
  UserFilled,
}

export function menuIcon(name) {
  return MENU_ICONS[name] || Grid
}
