// Line icons drawn with react-native-svg. Pass color + size.

import React from "react";
import Svg, { Path, Circle, Rect } from "react-native-svg";

type IconProps = { color?: string; size?: number; filled?: boolean };

export const HomeIcon = ({ color = "#000", size = 22, filled }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path
      d="M3.5 11.2L12 4l8.5 7.2v8.3a1.5 1.5 0 01-1.5 1.5h-4v-6H9v6H5a1.5 1.5 0 01-1.5-1.5v-8.3z"
      stroke={color}
      strokeWidth={1.8}
      strokeLinejoin="round"
      fill={filled ? color : "none"}
      fillOpacity={filled ? 0.12 : 0}
    />
  </Svg>
);

export const CalendarIcon = ({ color = "#000", size = 22, filled }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Rect x="3.5" y="5.5" width="17" height="15" rx="2.5" stroke={color} strokeWidth={1.8}
      fill={filled ? color : "none"} fillOpacity={filled ? 0.12 : 0} />
    <Path d="M3.5 10h17M8 3.5v4M16 3.5v4" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
  </Svg>
);

export const FriendsIcon = ({ color = "#000", size = 22, filled }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Circle cx="9" cy="9" r="3.5" stroke={color} strokeWidth={1.8}
      fill={filled ? color : "none"} fillOpacity={filled ? 0.12 : 0} />
    <Path d="M3 19.5c0-3.3 2.7-6 6-6s6 2.7 6 6" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
    <Circle cx="16.5" cy="7.5" r="2.5" stroke={color} strokeWidth={1.8} />
    <Path d="M15 13.4a4.5 4.5 0 016 4.1" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
  </Svg>
);

export const ChatIcon = ({ color = "#000", size = 22, filled }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M4 5.5A2.5 2.5 0 016.5 3h11A2.5 2.5 0 0120 5.5v8a2.5 2.5 0 01-2.5 2.5H10l-4.5 4v-4H6.5A2.5 2.5 0 014 13.5v-8z"
      stroke={color} strokeWidth={1.8} strokeLinejoin="round" fill={filled ? color : "none"} fillOpacity={filled ? 0.12 : 0} />
  </Svg>
);

export const ProfileIcon = ({ color = "#000", size = 22, filled }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Circle cx="12" cy="8.5" r="3.8" stroke={color} strokeWidth={1.8}
      fill={filled ? color : "none"} fillOpacity={filled ? 0.12 : 0} />
    <Path d="M4 20c0-3.8 3.6-6.5 8-6.5s8 2.7 8 6.5" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
  </Svg>
);

export const BellIcon = ({ color = "#000", size = 20 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M6 16.5V11a6 6 0 0112 0v5.5l1.5 2H4.5l1.5-2z" stroke={color} strokeWidth={1.7} strokeLinejoin="round" />
    <Path d="M10 21a2 2 0 004 0" stroke={color} strokeWidth={1.7} strokeLinecap="round" />
  </Svg>
);

export const SparkleIcon = ({ color = "#B33405", size = 16 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M12 2.5l2 6 6 2-6 2-2 6-2-6-6-2 6-2 2-6z" fill={color} />
    <Path d="M19 14l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1 1-2.5z" fill={color} opacity={0.7} />
  </Svg>
);

export const ArrowRightIcon = ({ color = "#000", size = 18 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M5 12h14m-6-6l6 6-6 6" stroke={color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
  </Svg>
);

export const PinIcon = ({ color = "#000", size = 13 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M12 22s-7-6.5-7-12a7 7 0 0114 0c0 5.5-7 12-7 12z" stroke={color} strokeWidth={1.8} />
    <Circle cx="12" cy="10" r="2.5" stroke={color} strokeWidth={1.8} />
  </Svg>
);

export const ClockIcon = ({ color = "#000", size = 13 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Circle cx="12" cy="12" r="9" stroke={color} strokeWidth={1.8} />
    <Path d="M12 7v5l3.5 2" stroke={color} strokeWidth={1.8} strokeLinecap="round" />
  </Svg>
);

export const CheckIcon = ({ color = "#2F7A4D", size = 14 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M4 12.5l5 5L20 6.5" stroke={color} strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" />
  </Svg>
);

export const StarIcon = ({ color = "#A36218", size = 12 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill={color}>
    <Path d="M12 2l3 7 7 .8-5.3 4.7L18.2 22 12 18l-6.2 4 1.5-7.5L2 9.8 9 9l3-7z" />
  </Svg>
);

export const PlusIcon = ({ color = "#000", size = 16 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M12 5v14M5 12h14" stroke={color} strokeWidth={2.2} strokeLinecap="round" />
  </Svg>
);

export const ChevronLeftIcon = ({ color = "#000", size = 14 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M14 6l-6 6 6 6" stroke={color} strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />
  </Svg>
);

export const SendIcon = ({ color = "#fff", size = 18 }: IconProps) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Path d="M3 12L21 4l-3 17-5-7-10-2z" stroke={color} strokeWidth={1.6} strokeLinejoin="round"
      fill={color} fillOpacity={0.15} />
  </Svg>
);

// Wordmark glyph — two heads over two shoulders inside the clay tile.
export const SeatallGlyph = ({ size = 13 }: { size?: number }) => (
  <Svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <Circle cx="8" cy="9" r="3" fill="#fff" />
    <Circle cx="16" cy="9" r="3" fill="#fff" opacity={0.85} />
    <Path d="M3 19c0-2.5 2.2-4 5-4s5 1.5 5 4M11 19c0-2.5 2.2-4 5-4s5 1.5 5 4"
      stroke="#fff" strokeWidth={1.8} strokeLinecap="round" fill="none" />
  </Svg>
);
