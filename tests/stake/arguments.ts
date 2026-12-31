/** Arguments of the calls /stake signs, in the order of the runtime. */
export const ARGUMENTS = {
  addStakeLimit: ['hotkey', 'netuid', 'amountStaked', 'limitPrice', 'allowPartial'],
  removeStakeLimit: ['hotkey', 'netuid', 'amountUnstaked', 'limitPrice', 'allowPartial'],
  mintGammaWithStake: ['originHotkey', 'destinationHotkey', 'netuid', 'alphaAmount', 'minAmountOut', 'dailySpendCap'],
};
