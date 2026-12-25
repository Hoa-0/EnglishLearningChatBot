// Số thập phân cho người học: dấu phẩy như tiếng Việt (2,78), thống nhất với câu "sai số khoảng ±0,47".
// Phần kỹ thuật (công tắc Chi tiết kỹ thuật) vẫn dùng dấu chấm.
export const dec2 = (x: number) => x.toFixed(2).replace(".", ",");
export const dec1 = (x: number) => x.toFixed(1).replace(".", ",");
