import DeleteIcon from '../delete.svg?react';
import RefreshIcon from './actions/refresh.svg?react';
import ConnectivityIcon from './actions/connectivity.svg?react';
import EditIcon from './actions/edit.svg?react';
import EnableIcon from './actions/enable.svg?react';
import DisableIcon from './actions/disable.svg?react';
import xiaoyiLogo from './channels/xiaoyi.svg';
import feishuLogo from './channels/feishu.svg';
import dingtalkLogo from './channels/dingtalk.svg';
import telegramLogo from './channels/telegram.svg';
import discordLogo from './channels/discord.svg';
import slackLogo from './channels/slack.svg';
import whatsappLogo from './channels/whatsapp.svg';
export const settingsActionIcons = {
  refresh: RefreshIcon,
  test: ConnectivityIcon,
  edit: EditIcon,
  enable: EnableIcon,
  disable: DisableIcon,
  delete: DeleteIcon,
} as const;

export const settingsChannelLogos = {
  xiaoyi: xiaoyiLogo,
  feishu: feishuLogo,
  dingtalk: dingtalkLogo,
  telegram: telegramLogo,
  discord: discordLogo,
  slack: slackLogo,
  whatsapp: whatsappLogo,
} as const;
